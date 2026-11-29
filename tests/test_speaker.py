import time

import numpy as np

import config
from state import State
from voice.tts import Speaker, TTSError, clean_for_speech


class Out:
    def __init__(self):
        self.played = 0

    def play(self, pcm, sr, on_level, stop):
        self.played += 1
        time.sleep(0.02)


class OkSynth:
    def synthesize(self, text, lang):
        return np.zeros(100, np.int16), 24000


class OfflineSynth:
    def synthesize(self, text, lang):
        raise TTSError("no internet")


def test_tts_failure_falls_back_to_text():
    st, printed = State(), []
    sp = Speaker(st, synth=OfflineSynth(), out=Out(), printer=printed.append)
    sp.say("Hello there.", "en")
    assert sp.wait(timeout=2)
    assert printed == ["Onyx: Hello there."] and sp.failures == 1
    assert not st.speaking


def test_mic_stays_muted_for_echo_tail():
    st = State()
    sp = Speaker(st, synth=OkSynth(), out=Out(), printer=lambda *_: None)
    sp.say("One.", "en")
    sp.say("Two.", "en")
    assert st.speaking and not st.mic_open()
    assert sp.wait(timeout=2)
    assert not st.speaking
    assert not st.mic_open()  # still in the echo tail
    time.sleep(config.ECHO_TAIL_SECONDS + 0.05)
    assert st.mic_open()


def test_stop_cuts_speech_off():
    st = State()
    sp = Speaker(st, synth=OkSynth(), out=Out(), printer=lambda *_: None)
    for i in range(20):
        sp.say(f"Sentence {i}.", "en")
    sp.stop()
    assert sp.wait(timeout=2)
    assert sp.out.played < 20


def test_urls_and_markdown_are_not_read_aloud():
    assert clean_for_speech("See **this** at https://example.com/x?y=1 now") == "See this at now"
