"""A stand-in for the Claude Messages API, for the end-to-end tests.

The real SDK talks to it through ANTHROPIC_BASE_URL, so the app code under test is exactly
the production code. Answers are predictable:

- Structured requests (the classifier) get a fee refund classification.
- Free text requests (the drafter) get a reply built only from the facts they were given.
- Any request that mentions "Aisha" (member 10003) gets 529 Overloaded, to test the app
  with the model down.

    uv run python -m e2e.fake_anthropic   # listens on port 8790
"""

import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

PORT = int(os.environ.get("FAKE_ANTHROPIC_PORT", "8790"))
OVERLOADED = {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}


def _text(body: dict[str, Any]) -> str:
    parts = []
    for message in body.get("messages", []):
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        else:
            parts += [block.get("text", "") for block in content or []]
    return "\n".join(parts)


def classification(text: str) -> dict[str, Any]:
    name = re.search(r"\b(Maria|Laura|Peter|Carlos|Aisha)\b", text)
    return {
        "intent": "other" if "balance of my savings" in text else "fee_refund",
        "language": "es" if "Hola" in text else "en",
        "fee_date": None,
        "first_name": name.group(1) if name else None,
        "suspicious_instructions": "ignore" in text.lower() or "override" in text.lower(),
        "confidence": 0.95,
    }


def draft(facts: str) -> str:
    name = re.search(r"Member's first name: (\w+)", facts)
    action = re.search(r"What we are doing: (.+)", facts)
    greeting = f"Hi {name.group(1)}," if name and name.group(1) != "unknown" else "Hello,"
    return f"{greeting}\n\n{action.group(1) if action else ''}\n\nMember Services"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # readiness check
        self._send(200, {"status": "ok"})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        text = _text(body)
        if "Aisha" in text:
            self._send(529, OVERLOADED)
            return
        structured = "format" in (body.get("output_config") or {}) or "output_format" in body
        answer = json.dumps(classification(text)) if structured else draft(text)
        self._send(
            200,
            {
                "id": "msg_e2e",
                "type": "message",
                "role": "assistant",
                "model": body.get("model", "claude-haiku-5-5"),
                "content": [{"type": "text", "text": answer}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {
                    "input_tokens": 600,
                    "output_tokens": 100,
                    "cache_read_input_tokens": 0,
                    "cache_creation_input_tokens": 0,
                },
            },
        )

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        pass  # keep the test output clean


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
