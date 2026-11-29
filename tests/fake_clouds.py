"""One local HTTP server that speaks enough of the Anthropic, OpenAI and Gemini
APIs for the real SDKs to work against it. Each provider's reply (or failure)
is set per test; every request is recorded."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeClouds:
    def __init__(self):
        self.requests = []  # (provider, path, headers, body)
        self.reply = {"anthropic": "Claude's answer.\nSPOKEN: Claude says hello.",
                      "openai": "GPT's answer.\nSPOKEN: GPT says hello.",
                      "gemini": "Gemini's answer.\nSPOKEN: Gemini says hello."}
        self.fail = {}  # provider -> HTTP status to return
        self.refuse = set()  # providers that refuse / return nothing
        self.usage = (1200, 300)
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                body = json.loads(raw or b"{}")
                path = self.path
                prov = ("anthropic" if "/messages" in path else "openai" if "/responses" in path
                        else "gemini" if "generateContent" in path else "?")
                outer.requests.append((prov, path, dict(self.headers), body))
                if prov in outer.fail:
                    code = outer.fail[prov]
                    err = {"error": {"type": "api_error", "message": "simulated failure", "code": code,
                                     "status": "UNAVAILABLE"}}
                    if prov == "anthropic":
                        err = {"type": "error", "error": {"type": "overloaded_error", "message": "simulated"}}
                    return self._send(code, err)
                text = outer.reply[prov]
                tin, tout = outer.usage
                if prov == "anthropic":
                    refused = prov in outer.refuse
                    return self._send(200, {
                        "id": "msg_1", "type": "message", "role": "assistant", "model": body.get("model"),
                        "content": [] if refused else [{"type": "text", "text": text}],
                        "stop_reason": "refusal" if refused else "end_turn", "stop_sequence": None,
                        "usage": {"input_tokens": tin, "output_tokens": tout}})
                if prov == "openai":
                    content = [] if prov in outer.refuse else [
                        {"type": "output_text", "text": text, "annotations": []}]
                    return self._send(200, {
                        "id": "resp_1", "object": "response", "created_at": 1, "status": "completed",
                        "model": body.get("model"), "output": [{"type": "message", "id": "m1", "role": "assistant",
                                                                "status": "completed", "content": content}],
                        "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
                        "usage": {"input_tokens": tin, "output_tokens": tout, "total_tokens": tin + tout,
                                  "input_tokens_details": {"cached_tokens": 0},
                                  "output_tokens_details": {"reasoning_tokens": 0}}})
                parts = [] if prov in outer.refuse else [{"text": text}]
                return self._send(200, {
                    "candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": tin, "candidatesTokenCount": tout,
                                      "totalTokenCount": tin + tout}})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def bodies(self, prov):
        return [b for p, _, _, b in self.requests if p == prov]

    def close(self):
        self.server.shutdown()
