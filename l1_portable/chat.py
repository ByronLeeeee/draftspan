"""Small OpenAI-compatible streaming text client. No redirects or retries."""
from __future__ import annotations

from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPSConnection
from ipaddress import ip_address
import json
from math import isfinite
from urllib.parse import urlsplit

from .batch import fanout, StreamError


@dataclass
class Answer:
    text: str = field(repr=False)
    finish: str
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None


class IncompleteStream(Exception):
    pass


def _endpoint(base_url, allow_http):
    p = urlsplit(base_url)
    if (p.scheme not in ("https", "http") or not p.hostname or p.username is not None
            or p.password is not None or p.query or p.fragment or p.port == 0):
        raise ValueError("supply an API root such as http://127.0.0.1:8080/v1")
    if p.scheme == "http" and not allow_http:
        try:
            local = ip_address(p.hostname).is_loopback
        except ValueError:
            local = p.hostname == "localhost"
        if not local:
            raise ValueError("use HTTPS or explicitly allow HTTP on a trusted network")
    cls = HTTPSConnection if p.scheme == "https" else HTTPConnection
    return cls, p.hostname, p.port, p.path.rstrip("/") + "/chat/completions"


def _events(stream):
    event = []
    total = 0
    while True:
        raw = stream.readline(1_048_577)
        if not raw:
            break
        total += len(raw)
        if len(raw) > 1_048_576 or total > 64 * 1024 * 1024:
            raise IncompleteStream()
        line = raw.rstrip(b"\r\n")
        if not line and event:
            yield b"\n".join(event).decode("utf-8")
            event.clear()
        elif line.startswith(b"data:"):
            event.append(line[5:].lstrip(b" "))
    if event:
        yield b"\n".join(event).decode("utf-8")


def _parse(stream, ready):
    pieces = []
    finish = prompt = output = cached = None
    seen = False
    for data in _events(stream):
        if data.strip() == "[DONE]":
            if finish is None or (not seen and finish != "content_filter"):
                raise IncompleteStream()
            return Answer("".join(pieces), finish, prompt, output, cached)
        obj = json.loads(data)
        if not isinstance(obj, dict) or obj.get("error"):
            raise IncompleteStream()
        usage = obj.get("usage") or {}
        detail = usage.get("prompt_tokens_details") or {}
        timing = obj.get("timings") or {}
        def count(a, b):
            return a if type(a) is int and a >= 0 else b
        prompt = count(usage.get("prompt_tokens"), prompt)
        output = count(usage.get("completion_tokens"), output)
        cached = count(detail.get("cached_tokens"), count(timing.get("cache_n"), cached))
        for choice in obj.get("choices") or []:
            if not isinstance(choice, dict) or choice.get("index", 0) != 0:
                raise IncompleteStream()
            delta = choice.get("delta") or {}
            if not isinstance(delta, dict) or delta.get("tool_calls") or delta.get("function_call"):
                raise IncompleteStream()
            val = delta.get("content")
            fields = (val, delta.get("reasoning_content"), delta.get("reasoning"))
            if any(x is not None and not isinstance(x, str) for x in fields):
                raise IncompleteStream()
            reason = choice.get("finish_reason")
            if reason not in (None, "stop", "length", "content_filter"):
                raise IncompleteStream()
            if finish is not None:
                # Some providers repeat the terminal choice on the usage frame.
                if not usage or reason not in (None, finish) or any(fields):
                    raise IncompleteStream()
                continue
            if not seen and any(fields):
                ready()
                seen = True
            if val:
                pieces.append(val)
            finish = reason
    raise IncompleteStream()


def chat_batch(*, base_url: str, model: str, material: str, questions: list[str],
               system: str = "", api_key: str | None = None, max_tokens: int = 256,
               temperature: float = 0, mode: str = "direct", wait_seconds: float = 3.5,
               parallel: int = 8, timeout: float = 90, usage: bool = True,
               profile: str = "standard", allow_http: bool = False):
    """Use one principal and one material for this batch, independent questions."""
    if (not isinstance(questions, (list, tuple)) or not 1 <= len(questions) <= 128
            or any(not isinstance(s, str) or not s.strip() for s in (model, material, *questions))
            or not isinstance(system, str) or profile not in ("standard", "ninfer")):
        raise ValueError("expected model, nonempty material and 1..128 text questions")
    if (type(max_tokens) is not int or max_tokens <= 0 or not isfinite(timeout) or timeout <= 0
            or not isfinite(temperature) or not 0 <= temperature <= 2):
        raise ValueError("invalid request limits")
    questions = tuple(questions)
    cls, host, port, path = _endpoint(base_url, allow_http)
    headers = {"Accept": "text/event-stream", "Content-Type": "application/json"}
    if api_key:
        if not isinstance(api_key, str) or any(
                ord(c) > 255 or c.isspace() or not c.isprintable() for c in api_key):
            raise ValueError("invalid credential")
        headers["Authorization"] = "Bearer " + api_key
    common = [{"role": "system", "content": system}] if system else []

    def run(i, ready):
        suffix = "\n\n" + questions[i]
        if profile == "ninfer":
            content = [{"type": "text", "text": material,
                        "prompt_cache_breakpoint": {"mode": "explicit"}},
                       {"type": "text", "text": suffix}]
        else:
            content = material + suffix
        body = dict(model=model, messages=common + [{"role": "user", "content": content}],
                    stream=True, max_tokens=max_tokens, temperature=temperature)
        if usage:
            body["stream_options"] = {"include_usage": True}
        conn = cls(host, port, timeout=timeout)
        try:
            conn.request("POST", path, json.dumps(body, ensure_ascii=False).encode(), headers)
            with conn.getresponse() as res:
                if res.status != 200:
                    raise StreamError(res.status)
                if res.getheader("Content-Type", "").split(";")[0].strip().lower() != "text/event-stream":
                    raise IncompleteStream()
                return _parse(res, ready)
        finally:
            conn.close()

    return fanout(len(questions), run, mode=mode, wait_seconds=wait_seconds, parallel=parallel)
