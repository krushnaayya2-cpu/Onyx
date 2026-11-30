"""The assistant loop: wake word -> listen -> think -> tool -> speak.

Threads:
- voice: reads the mic, finds utterances, checks the wake word, queues commands
- worker: takes commands (spoken or typed) one at a time and handles them
The orb runs on the main thread and only reads `state`.
"""
from __future__ import annotations

import logging
import queue
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import config
import intents
import phrases
import settings
from brain import Brain, BrainError
from memory import context as memory_context
from memory import conversation, notes, reminders, speech
from safety import audit_log, context, rules
from skills import learn as skill_learn
from skills import match as skill_match
from skills import runner as skill_runner
from skills import store as skill_store
from skills.learn import Run, Step
from safety import confirm as safe_confirm
from safety import requests as guard
from safety.killswitch import is_stop, kill
from safety.sensitive import redact
from tools import TOOLS, run_tool
from state import State
from voice.mic import MicError, Microphone
from voice.tts import Speaker
from voice.vad import Segmenter, calibrate_threshold
from voice import language
from voice.wake import match_wake, might_be_wake

log = logging.getLogger("onyx")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


@dataclass
class Command:
    text: str
    lang: str
    source: str  # "voice" | "text"


_DONE = {"done", "ok", "okay", "finished", "continue", "go", "go on", "yes", "ho gaya", "kar liya", "ho gya",
         "हो गया", "हो गई", "कर लिया", "हाँ", "हां", "झालं", "झाले", "केलं", "हो", "होय", "पुढे"}


def _is_done(text: str) -> bool:
    import unicodedata
    t = unicodedata.normalize("NFC", text.lower()).strip(" .!।")
    return t in _DONE or any(t.startswith(d + " ") or t.endswith(" " + d) for d in _DONE)


def guess_lang(text: str) -> str:
    """For typed text: English, Hindi, Marathi or Hinglish, from the words used."""
    return language.detect(text)


def is_barge_in(text: str) -> bool:
    """While Onyx speaks: only "Onyx stop" (or "ओनिक्स रुको"...) interrupts it."""
    wm = match_wake(text)
    if wm.matched:
        return is_stop(wm.command)
    return (not config.BARGE_IN_NEED_WAKE) and is_stop(text)


class Assistant:
    def __init__(self, state: State, speaker: Speaker, brain: Brain,
                 transcriber=None, mic: Optional[Microphone] = None, detector=None,
                 printer: Callable[[str], None] = print):
        self.state = state
        self.speaker = speaker
        self.brain = brain
        self.stt = transcriber
        self.mic = mic
        self.detector = detector  # openWakeWord or None (= text match)
        self.printer = printer
        self.commands: "queue.Queue[Command]" = queue.Queue()
        self.busy = threading.Event()
        self.last_lang = config.DEFAULT_LANG
        self.voice_ok = False
        self.voice_ready = threading.Event()  # set once the mic is calibrated
        self.expecting_answer = threading.Event()  # a yes/no question is waiting
        self.answers: "queue.Queue[str]" = queue.Queue()
        self._said: list[str] = []  # what Onyx said for the current command (conversation log)
        self._run = Run("", config.DEFAULT_LANG)  # steps of the current command (skills learn from it)
        kill.on_trigger(self._on_kill)
        # Browser: the orb shows "working" while a page action runs; tools can ask the user
        # to do something themselves (password, CAPTCHA) and wait for "done".
        import tools.browser as browser_tools
        from browser.controller import controller as browser
        browser.on_activity = lambda busy: self.state.set_mode("working" if busy else "thinking")
        browser_tools.user_hook = lambda what: self.wait_for_user("user", what)

    def _on_kill(self) -> None:
        """Kill switch pulled: silence, forget queued work, answer any question with no."""
        self.speaker.stop()
        while True:
            try:
                self.commands.get_nowait()
            except queue.Empty:
                break
        if self.expecting_answer.is_set():
            self.answers.put("")
        reminders.dismiss_ringing()  # "stop" also silences an alarm
        if not self.busy.is_set():
            self.state.set_mode("idle")

    # --- entry points --------------------------------------------------------
    def submit(self, text: str, lang: Optional[str] = None, source: str = "text") -> None:
        text = text.strip()
        command = match_wake(text).command if match_wake(text).matched else text
        if text and is_stop(command):
            kill.trigger(source)  # never queued: acts immediately
            return
        if text and self.expecting_answer.is_set():
            self.answers.put(text)  # the reply to "Should I...? yes or no"
            return
        if text:
            self.busy.set()
            self.commands.put(Command(text, lang or guess_lang(text), source))

    def worker_loop(self) -> None:
        while self.state.running:
            try:
                cmd = self.commands.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                self._said = []
                self.handle(cmd)
                self._log_conversation(cmd)
                if kill.halted:
                    self.speaker.say(phrases.say("stopped", self.last_lang), self.last_lang)
            except Exception:
                log.exception("command failed: %s", cmd.text)
                self._speak(phrases.say("error", cmd.lang), cmd.lang)
            finally:
                self.speaker.wait(timeout=60)
                if self.mic:
                    self.mic.flush()  # drop anything heard while we were busy
                if self.state.mode != "listening":
                    self.state.set_mode("idle")
                if self.commands.empty():
                    self.busy.clear()

    # --- handling one command --------------------------------------------------
    def handle(self, cmd: Command) -> None:
        text, lang = cmd.text, cmd.lang
        if cmd.source == "text":
            wm = match_wake(text)  # "onyx open notepad" typed works too
            if wm.matched:
                text = wm.command
        if cmd.source == "voice":
            # Whisper often hears Marathi as Hindi and Hinglish as English: check the words.
            lang = language.detect(text, lang)
        self._forced_lang = settings.reply_language()  # "change your voice to Hindi"
        kill.reset()  # a new command starts with the switch released
        context.set_command(text, cmd.source, lang)
        self._command_text = text
        log.info("command [%s/%s]: %s", cmd.source, lang, text)
        if cmd.source == "voice":
            self.printer(f"You: {redact(text)}")
        if not text:
            self._speak(phrases.say("yes", lang), lang)
            return
        self.state.set_mode("thinking")

        refusal = guard.screen(text)
        if refusal:
            # Payments, trading, CAPTCHAs, exams, secrets: refuse before planning anything.
            audit_log.write("refused", kind=refusal)
            log.info("refused (%s)", refusal)
            self._speak(guard.reply(refusal, lang if lang in config.LANGUAGES else "en"), lang)
            return

        if config.QUICK_INTENTS:
            intent = intents.match(text, lang)
            if intent:
                self._quick(intent)
                return
        if config.SKILLS and self._try_skill(text, lang):
            return  # done the way it was learned last time, without asking the model to plan
        if getattr(self, "_forced_lang", None):
            lang = self._forced_lang
        retired = skill_match.find(text, include_retired=True) if config.SKILLS else None
        replacing = retired[0] if retired and retired[0].retired else None
        self._run = Run(text, lang)
        t0 = time.monotonic()
        self._agent(text, lang, avoid=replacing)
        self._run.seconds = time.monotonic() - t0
        self._learn(replacing)

    def _quick(self, intent: "intents.Intent") -> None:
        """Run a matched everyday command; most take milliseconds, so act first, then talk."""
        forced = getattr(self, "_forced_lang", None)
        if forced and intent.lang != forced and intent.tool != "set_reply_language":
            regen = getattr(intent.reply, "regen", None)
            intent.lang = forced
            if regen:
                intent.reply = regen(forced)
        self.last_lang = intent.lang
        context.set_lang(intent.lang)
        if intent.tool == "ask_ai":
            self._ai_wait(intent.args, intent.lang)
        result = run_tool(intent.tool, intent.args, confirm=self.confirm)
        self._remember_task(intent.tool, intent.args, result)
        if result and not result.ok:
            self.printer(f"  ({result.message})")
            if result.message.startswith("cancelled"):
                self._speak(phrases.say("cancelled", intent.lang), intent.lang)  # you said no
            elif not result.message.startswith("stopped"):
                self._speak(intents.fail_reply(intent), intent.lang)
            return
        reply = intent.success_reply(result.data if result else None)
        if reply:
            self._speak(reply, intent.lang)

    def _agent(self, text: str, lang: str, avoid=None, note: str = "") -> None:
        """Ask the brain; run the tool it picks; show it info/failures so it can answer or continue."""
        try:
            ctx = memory_context.build(text)  # date/time + only the relevant memories
        except Exception:
            log.exception("memory context failed")
            ctx = ""
        if avoid is not None:
            ctx += ("\nLast time this was done with: " + " -> ".join(s["tool"] for s in avoid.steps)
                    + ". The user asked for a different way this time.")
        if note:
            ctx += "\n" + note
        reply = self._think(text, lang, context=ctx)
        steps = 0
        limit = config.MAX_TOOL_STEPS
        while reply is not None and reply.tool and not kill.halted:
            lang = reply.lang or lang
            self.last_lang = lang
            context.set_lang(lang)
            if reply.tool.startswith("browser_"):
                limit = max(limit, config.BROWSER_MAX_STEPS)  # web tasks take many small steps
                self._narrate(reply, lang)
            if reply.tool == "ask_ai" and not reply.say:
                self._ai_wait(reply.args or {}, lang)
            element = self._element_name(reply.tool, reply.args or {})
            result = run_tool(reply.tool, reply.args, confirm=self.confirm)
            if result is None:
                return
            self._run.steps.append(Step(reply.tool, dict(reply.args or {}), result.ok, result.message,
                                        result.data, reply.say, element))
            self._remember_task(reply.tool, reply.args, result)
            if reply.tool == "ask_ai" and result.ok and isinstance(result.data, dict):
                # Say the model's own short summary (no second local-model pass that could garble it).
                from tools.ai import spoken_reply
                self._speak(spoken_reply(result.data, lang), lang)
                self._run.succeeded = True
                return
            if reply.tool.startswith("browser_") and result.message.startswith("blocked"):
                result = self._browser_blocked(result, lang)
                if result is None:
                    return
            if not result.ok:
                self.printer(f"  ({result.message})")
            if result.message.startswith("stopped") or kill.halted:
                return
            if result.message.startswith("cancelled"):
                self._speak(phrases.say("cancelled", lang), lang)
                return
            tool = TOOLS.get(reply.tool)
            needs_followup = (not result.ok) or (tool is not None and tool.info) or reply.more
            steps += 1
            if not needs_followup:
                self._run.succeeded, self._run.final_say = True, reply.say
                return
            if steps >= limit:
                if not result.ok:
                    self._speak(phrases.say("tool_failed", lang), lang)
                return
            reply = self._think("", lang, (reply.tool, result.ok, result.message), context=ctx)
        if (reply is not None and not reply.tool and not kill.halted and self._run.steps
                and self._run.steps[-1].ok):
            self._run.succeeded, self._run.final_say = True, reply.say

    def _think(self, text: str, lang: str, tool_result=None, context: str = ""):
        """Stream one brain reply, speaking sentences as they arrive. None on error."""
        self.state.set_mode("thinking")
        reply_lang, reply = lang, None
        try:
            for kind, value in self.brain.think(text, lang, tool_result=tool_result, context=context):
                if kill.halted:
                    return None  # stop listening to the model mid-sentence
                if kind == "sentence":
                    sentence, slang = value
                    if slang in config.LANGUAGES:
                        reply_lang = slang
                    self._speak(sentence, reply_lang)
                elif kind == "reply":
                    reply = value
        except BrainError as e:
            log.warning("brain: %s", e)
            self.printer(f"  ({e})")
            self._speak(phrases.say(e.code, lang), lang)
            return None
        if reply is not None:
            reply.lang = reply.lang or reply_lang
        return reply

    # --- skills -----------------------------------------------------------------------
    @staticmethod
    def _element_name(tool: str, args: dict) -> str:
        """Browser steps are saved by the element's name; its [number] changes between pages."""
        if tool not in skill_learn.BROWSER_REF_TOOLS or "ref" not in args:
            return ""
        from browser import classify
        from browser.controller import controller
        el = classify.element(controller.snapshot, args.get("ref"))
        return (el or {}).get("name", "")

    def _learn(self, replacing=None) -> None:
        try:
            skill = skill_learn.learn(self._run, replacing)
            if skill:
                log.info("skill saved: %s (%s)", skill.name, skill.file)
        except Exception:
            log.exception("could not save the skill")

    def _try_skill(self, text: str, lang: str) -> bool:
        """Do the task the way it worked last time. True if a skill handled it."""
        found = skill_match.find(text)
        if not found:
            return False
        skill, params = found
        log.info("using skill '%s' with %s", skill.name, params)
        audit_log.write("skill", name=skill.name, params=params)
        t0 = time.monotonic()
        self.state.set_mode("thinking")

        def run_step(tool: str, args: dict):
            result = run_tool(tool, args, confirm=self.confirm)
            if result is not None:
                self._remember_task(tool, args, result)
            return result

        rep = skill_runner.replay(skill, params, run_step)
        seconds = time.monotonic() - t0
        st = skill.stats
        st["uses"] = st.get("uses", 0) + 1
        skill.last_used = skill_store.now()
        if rep.ok:
            st["successes"] = st.get("successes", 0) + 1
            n = st["successes"]
            st["replay_seconds"] = round((st.get("replay_seconds", 0.0) * (n - 1) + seconds) / n, 3)
            skill_store.save(skill)
            last = rep.steps[-1]
            tool = TOOLS.get(last.tool)
            if tool is not None and tool.info:
                # The result needs putting into words: one short model call, no planning.
                self._think(f"{text}\n(Already done with a saved skill. Result: {last.message[:1500]}. "
                            "Tell the user the answer briefly. Do not call a tool.)", lang)
            elif skill.say and params == skill.say_params:
                self._speak(skill.say, lang)
            else:
                self._speak(phrases.say("done", lang), lang)
            return True
        st["failures"] = st.get("failures", 0) + 1
        skill_store.save(skill)
        if rep.stopped:
            if rep.error.startswith("cancelled"):
                self._speak(phrases.say("cancelled", lang), lang)
            return True
        # A step failed: let the brain finish another way, then keep what worked.
        log.info("skill '%s' failed at step %s: %s; recovering", skill.name, rep.failed_at, rep.error)
        failed = skill.steps[rep.failed_at - 1]["tool"]
        done = ", ".join(f"{s.tool} ({s.message[:80]})" for s in rep.steps) or "nothing yet"
        self._run = Run(text, lang, steps=list(rep.steps))
        self._agent(text, lang, note=(f"A saved way of doing this failed at step {rep.failed_at} ({failed}): "
                                      f"{rep.error}. Already done: {done}. Finish the task a different way "
                                      "(another tool, the browser, or describe_screen + click_on)."))
        self._run.seconds = time.monotonic() - t0
        if self._run.succeeded:
            self._learn(replacing=skill)
        return True

    # --- browser ----------------------------------------------------------------------
    def _narrate(self, reply, lang: str) -> None:
        """A few words about what's happening, when the model didn't say anything itself."""
        if reply.say or not config.BROWSER_NARRATE:
            return
        a = reply.args or {}
        if reply.tool == "browser_open":
            from tools.browser import _domain, _url
            site = a.get("site", "")
            self._speak(phrases.say("browser_open", lang, x=_domain(_url(site) or "") or site), lang)
        elif reply.tool == "browser_search":
            self._speak(phrases.say("browser_search", lang, x=a.get("query", "")), lang)
        elif reply.tool == "browser_fill_form":
            self._speak(phrases.say("browser_fill", lang), lang)

    def _ai_wait(self, args: dict, lang: str) -> None:
        """Cloud answers can take a while: say so, unless it's a quick local one."""
        from ai_manager.router import KIND_WORDS, named_model
        from tools.ai import WAIT, _n
        task = str(args.get("task", ""))
        model = str(args.get("model") or "auto")
        named = named_model(model) or (model if model in config.AI_MODELS else None) or named_model(task)
        if named in ("local", "local-vision"):
            return
        if not named and not args.get("files") and not any(rx.search(task) for _, rx in KIND_WORDS):
            return
        who = _n(named, lang) if named else {"en": "a bigger model", "hi": "बड़े मॉडल", "mr": "मोठ्या मॉडेल"}[lang]
        self._speak((WAIT.get(lang) or WAIT["en"]).format(m=who), lang)

    def _browser_blocked(self, result, lang: str):
        """A page step Onyx must not do. Returns a result to show the model, or None to stop."""
        from tools.registry import ToolResult
        cat = result.data
        if cat in ("credentials", "captcha"):
            done = self.wait_for_user(cat, "", lang)
            return ToolResult(done, "the user did it themselves; read the page again and continue"
                              if done else "the user did not do it; stop and say so")
        if cat == "pay":
            self._speak(phrases.say("browser_pay", lang), lang)
            return None
        if cat == "exam":
            self._speak(guard.reply("exam", lang), lang)
            return None
        return result

    def wait_for_user(self, kind: str, what: str = "", lang: Optional[str] = None) -> bool:
        """Ask the user to do something in the browser themselves; wait for 'done'."""
        lang = lang or self.last_lang
        key = {"credentials": "browser_credentials", "captcha": "browser_captcha"}.get(kind, "browser_user")
        audit_log.write("browser_handoff", kind=kind, what=what)
        while not self.answers.empty():
            self.answers.get_nowait()
        self.expecting_answer.set()
        try:
            self._speak(phrases.say(key, lang, what=what) if key == "browser_user" else phrases.say(key, lang), lang)
            self.speaker.wait(timeout=30)
            if self.mic:
                self.mic.flush()
            self.state.set_mode("listening")
            try:
                answer = self.answers.get(timeout=config.USER_ACTION_TIMEOUT)
            except queue.Empty:
                answer = None
        finally:
            self.expecting_answer.clear()
        ok = bool(answer) and not kill.halted and _is_done(answer)
        log.info("user handoff (%s): %r -> %s", kind, redact(answer or ""), ok)
        return ok

    # --- memory ---------------------------------------------------------------------
    _TASK_CATEGORIES = {"open", "create", "organise", "delete", "run_program", "send", "post", "submit",
                        "install", "settings", "power", "network_off"}

    def _remember_task(self, tool: str, args: dict, result) -> None:
        """Past tasks ("opened Resume 2026.pdf") become searchable memories."""
        if not (config.TASK_MEMORY and result is not None and result.ok):
            return
        try:
            if rules.category(tool, args) in self._TASK_CATEGORIES:
                notes.add(f"{getattr(self, '_command_text', '')} -> {result.message}", "task", self.last_lang)
        except Exception:
            log.exception("could not record task")

    def _log_conversation(self, cmd: "Command") -> None:
        try:
            conversation.log_turn("user", cmd.text)
            if self._said:
                conversation.log_turn("onyx", " ".join(self._said))
            self._last_command = time.monotonic()
            self._schedule_summary()
        except Exception:
            log.exception("conversation log failed")

    def _schedule_summary(self) -> None:
        """Update the conversation summary only once you've been quiet for a while: on a laptop
        CPU it takes several seconds, and a command spoken meanwhile would wait behind it."""
        if getattr(self, "_summary_timer", None) is not None:
            self._summary_timer.cancel()

        def run():
            try:
                if self.busy.is_set():
                    self._schedule_summary()  # a command is running; try again later
                elif time.monotonic() - getattr(self, "_last_command", 0) >= config.SUMMARY_IDLE_SECONDS * 0.9:
                    conversation.maybe_summarize(self.brain.summarize, background=False)
            except Exception:
                log.exception("conversation summary failed")
        self._summary_timer = threading.Timer(config.SUMMARY_IDLE_SECONDS, run)
        self._summary_timer.daemon = True
        self._summary_timer.start()

    def announce(self, r) -> None:
        """Called by the reminder scheduler when something is due."""
        lang = r.lang if r.lang in config.LANGUAGES else self.last_lang
        text = speech.announce(r.text, r.kind, r.due_dt, lang, r.late_by)
        self.printer(f"  ⏰ {text}")
        if config.CHIME:
            self.speaker.chime()
        self.speaker.say(text, lang)

    # --- confirmation -------------------------------------------------------------
    def confirm(self, tool, args: dict, english: str) -> bool:
        """Say exactly what will happen; wait for a spoken (or typed) yes. Unclear or silent = no."""
        if kill.halted:
            return False
        lang = self.last_lang
        question = safe_confirm.question(tool.name, args, english, lang)
        while not self.answers.empty():
            self.answers.get_nowait()
        self.expecting_answer.set()
        answer = None
        try:
            self._speak(question, lang)
            self.speaker.wait(timeout=30)
            if self.mic:
                self.mic.flush()
            self.state.set_mode("listening")
            try:
                answer = self.answers.get(timeout=config.CONFIRM_TIMEOUT)
            except queue.Empty:
                answer = None
        finally:
            self.expecting_answer.clear()
        ok = safe_confirm.is_yes(answer) and not kill.halted
        log.info("confirm %s: answer=%r -> %s", tool.name, redact(answer or ""), "yes" if ok else "no")
        audit_log.write("confirmation", tool=tool.name, question=question, answer=answer or "", yes=ok)
        self.state.set_mode("thinking")
        return ok

    def _speak(self, text: str, lang: str) -> None:
        if kill.halted:
            return  # after "stop", nothing more is said (except "Stopped.")
        self._said.append(text)
        self.speaker.say(text, lang if lang in config.VOICES else config.DEFAULT_LANG)

    # --- voice ----------------------------------------------------------------
    def start_mic(self) -> bool:
        if self.mic is None:
            return False
        try:
            self.mic.start()
        except MicError as e:
            log.warning("%s", e)
            self.voice_ok = False
            return False
        self.voice_ok = True
        return True

    def calibrate(self) -> Segmenter:
        frames = self.mic.record(config.CALIBRATE_SECONDS)
        floor, threshold = calibrate_threshold(frames)
        log.info("mic calibrated: noise %.4f, threshold %.4f (%d frames)", floor, threshold, len(frames))
        return Segmenter(floor)

    def voice_loop(self) -> None:
        seg = self.calibrate()
        if config.BARGE_IN:
            threading.Thread(target=self._barge_loop, args=(seg.noise_floor,), name="barge-in",
                             daemon=True).start()
        self.voice_ready.set()
        awaiting_until = 0.0  # >now: the next utterance is a command (no wake word needed)
        last_frame = time.monotonic()
        while self.state.running:
            frame = self.mic.read(timeout=0.5)
            now = time.monotonic()
            if frame is None:
                # No audio for a while although the mic should be open: device lost.
                if self.state.mic_open() and not self.busy.is_set() and now - last_frame > 5:
                    self._recover_mic()
                    last_frame = time.monotonic()
                continue
            last_frame = now
            answering = self.expecting_answer.is_set()
            if self.state.paused:
                seg.reset()
                continue
            if self.busy.is_set() and not answering:
                # Busy: only "Onyx stop" / "stop" / "रुको" is listened for.
                utterance = seg.feed(frame)
                if utterance is not None:
                    self._check_stop(utterance)
                continue

            awaiting = now < awaiting_until or answering
            if self.detector is not None and not awaiting and self.detector.feed(frame):
                log.info("wake word (openWakeWord)")
                awaiting_until = now + config.COMMAND_TIMEOUT
                self.state.set_mode("listening")
                seg.reset()
                continue

            utterance = seg.feed(frame)
            if seg.in_speech and (awaiting or self.detector is None):
                self.state.set_mode("listening")
                self.state.level = seg.level01()
            elif self.state.mode == "listening" and not awaiting:
                self.state.set_mode("idle")
            if awaiting and not seg.in_speech:
                self.state.level *= 0.8  # decay

            if utterance is None:
                continue
            if self.detector is not None and not awaiting:
                continue  # openWakeWord mode: random speech is never transcribed

            if not awaiting:
                # Cheap first look: is this "Onyx ..." at all? (background talk stops here)
                try:
                    quick = self.stt.quick_text(utterance) if hasattr(self.stt, "quick_text") else None
                except Exception:
                    log.exception("wake check failed")
                    quick = None
                if quick is not None and not might_be_wake(quick):
                    self.state.set_mode("idle")
                    continue
            if awaiting:
                self.state.set_mode("thinking")
            try:
                tr = self.stt.transcribe(utterance)
            except Exception:
                log.exception("transcription failed")
                self.state.set_mode("idle")
                continue
            log.info("heard [%s %.2f, %.2fs]: %s", tr.lang, tr.lang_prob, tr.seconds, tr.text)

            if answering:
                if is_stop(tr.text):
                    kill.trigger("voice")
                    continue
                self.answers.put(tr.text)  # yes/no for confirm(); no wake word needed
                continue
            if awaiting:
                awaiting_until = 0.0
                if tr.text:
                    wm = match_wake(tr.text)  # "Onyx ... open notepad" after a bare "Onyx"
                    self.submit(wm.command if wm.matched else tr.text, tr.lang, "voice")
                else:
                    self.state.set_mode("idle")
                continue

            wm = match_wake(tr.text)
            if not wm.matched:
                self.state.set_mode("idle")
                continue
            if wm.command and is_stop(wm.command):
                kill.trigger("voice")
                self.state.set_mode("idle")
                continue
            if wm.command:
                self.submit(wm.command, tr.lang, "voice")
            else:
                # Bare "Onyx": wait for the command.
                awaiting_until = time.monotonic() + config.COMMAND_TIMEOUT
                self.state.set_mode("listening")

    def _barge_loop(self, noise_floor: float) -> None:
        """While Onyx is speaking, listen in short windows for "Onyx stop" and cut it off."""
        seg = Segmenter(noise_floor * config.BARGE_IN_LOUDER, silence_s=0.35, max_s=2.5)
        while self.state.running:
            try:
                frame = self.mic.barge_q.get(timeout=0.5)
            except queue.Empty:
                seg.reset()
                continue
            utterance = seg.feed(frame)
            if utterance is None:
                continue
            try:
                quick = self.stt.quick_text(utterance) if hasattr(self.stt, "quick_text") else None
                if quick is not None and not might_be_wake(quick):
                    continue  # not "Onyx ...": Onyx's own voice or other talk
                text = self.stt.transcribe(utterance).text
            except Exception:
                log.exception("transcription failed (barge-in)")
                continue
            if text and is_barge_in(text):
                log.info("interrupted while speaking: %s", text)
                kill.trigger("voice-interrupt")

    def _check_stop(self, utterance) -> None:
        try:
            text = self.stt.transcribe(utterance).text
        except Exception:
            log.exception("transcription failed")
            return
        wm = match_wake(text)
        if is_stop(wm.command if wm.matched else text):
            log.info("heard stop while busy: %s", text)
            kill.trigger("voice")

    def _recover_mic(self) -> None:
        log.warning("microphone stopped sending audio; reopening")
        lang = self.last_lang
        if not getattr(self, "_mic_lost", False):
            self._mic_lost = True
            self._speak(phrases.say("mic_lost", lang), lang)
        self.mic.stop()
        try:
            self.mic.start()
            log.info("microphone recovered")
            self._mic_lost = False
            self._speak(phrases.say("mic_back", lang), lang)
        except MicError as e:
            log.warning("microphone still unavailable: %s", e)
            time.sleep(2)
