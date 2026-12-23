"""Read one cohort from UTF-8 JSON; do not log keys or prompts."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path

from .chat import chat_batch
from ._cli import write_json


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="JSON with material, questions, optional system")
    p.add_argument("--base-url", required=True, help="API root including /v1")
    p.add_argument("--model", required=True)
    p.add_argument("--mode", choices=["direct", "first", "complete", "serial"], default="direct")
    p.add_argument("--profile", choices=["standard", "ninfer"], default="standard")
    p.add_argument("--key-env", help="read credentials only from this explicitly named variable")
    p.add_argument("--max-tokens", type=int, default=256)
    p.add_argument("--wait-seconds", type=float, default=3.5)
    p.add_argument("--timeout", type=float, default=90, help="socket timeout, seconds")
    p.add_argument("--parallel", type=int, default=8)
    p.add_argument("--allow-http", action="store_true", help="allow HTTP beyond loopback")
    p.add_argument("--no-usage", action="store_true", help="omit stream_options")
    p.add_argument("--metrics-only", action="store_true", help="omit answer text from stdout")
    args = p.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        if (not isinstance(data, dict) or set(data) - {"material", "questions", "system"}
                or not {"material", "questions"} <= set(data)):
            p.error("expected material and questions, plus optional system")
        key = os.getenv(args.key_env) if args.key_env else None
        if args.key_env and not key:
            p.error("requested API key was not set")
        batch = chat_batch(**data, base_url=args.base_url, model=args.model,
                           api_key=key, mode=args.mode, profile=args.profile,
                           max_tokens=args.max_tokens, parallel=args.parallel,
                           timeout=args.timeout, wait_seconds=args.wait_seconds,
                           allow_http=args.allow_http, usage=not args.no_usage)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        p.error("invalid input or settings (" + type(exc).__name__ + ")")
    out = asdict(batch)
    if args.metrics_only:
        for row in out["items"]:
            if row["value"]:
                row["value"].pop("text")
    try:
        write_json(out)
    except OSError:
        p.error("output I/O failed")
    return int(any(row.error for row in batch.items))


if __name__ == "__main__":
    raise SystemExit(main())
