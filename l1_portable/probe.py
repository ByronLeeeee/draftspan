"""Explicit synthetic cache probe for a user-selected chat endpoint."""
import argparse
from dataclasses import asdict
import os
import secrets
from statistics import median

from .chat import chat_batch
from ._cli import write_json

MODES = ("direct", "first", "complete", "serial")


def material(rows, nonce):
    # Put the unique part before any long repeated text to keep conditions cold.
    return "Record " + nonce + "\n" + "\n".join(
        f"Item {i}: read a book at desk {i+10}." for i in range(1, rows + 1))


def metrics(batch):
    result = asdict(batch)
    for item in result["items"]:
        if item["value"]:
            item["value"]["has_text"] = bool(item["value"].pop("text"))
    return result


def summary(records):
    results = {}
    comparable = True
    counts = {"prompt_tokens": [], "output_tokens": []}
    for mode in MODES:
        subset = [r for r in records if r["mode"] == mode]
        if not subset:
            comparable = False
            continue
        valid = [r for r in subset if all(not x["error"] and x["first_ms"] is not None
                                           and x["value"]
                                           and x["value"].get("has_text", True)
                                           and x["value"]["finish"] != "content_filter"
                                           for x in r["items"])]
        if len(valid) != len(subset):
            comparable = False
        for r in valid:
            for key in counts:
                values = [item["value"][key] for item in r["items"]]
                if None in values or min(values) <= 0:
                    comparable = False
                else:
                    counts[key].append(sum(values))
        cache = [item["value"]["cached_tokens"] for r in valid for item in r["items"][1:]]
        def med(data):
            return None if not data or None in data else round(median(data), 3)
        results[mode] = dict(total=len(subset), ok=len(valid),
                             wait_expired=sum(r["release"] == "timeout" for r in valid),
                             median_batch_ms=med([r["elapsed_ms"] for r in valid]),
                             median_first_ms=med([x["first_ms"] for r in valid for x in r["items"]]),
                             median_follower_cache=med(cache))
    for amounts in counts.values():
        if not amounts or min(amounts) < .95 * max(amounts):
            comparable = False
    best = min(results, key=lambda m: results[m]["median_batch_ms"]) if comparable else None
    return dict(modes=results, comparable_volume=comparable, fastest_observed=best)


def probe(*, rounds=4, rows=24, count=4, **options):
    if not 1 <= rounds <= 12 or not 4 <= rows <= 4096 or not 2 <= count <= 8:
        raise ValueError("provide 1..12 rounds, 4..4096 rows and 2..8 questions")
    questions = [f"For item {1 + i*rows//count}, explain the task and location." for i in range(count)]
    records = []
    for i in range(rounds):
        j = i % len(MODES)
        for mode in MODES[j:] + MODES[:j]:
            row = metrics(chat_batch(material=material(rows, secrets.token_hex(8)),
                                     questions=questions, mode=mode, **options))
            row.update(mode=mode, trial=i)
            records.append(row)
            if all(item["error"] for item in row["items"]):
                return dict(summary=summary(records), records=records)
    return dict(summary=summary(records), records=records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base-url", required=True, help="only target a trusted API root")
    p.add_argument("--model", required=True)
    p.add_argument("--key-env")
    p.add_argument("--allow-http", action="store_true")
    p.add_argument("--no-usage", action="store_true")
    p.add_argument("--profile", default="standard", choices=["standard", "ninfer"])
    p.add_argument("--rounds", type=int, default=4)
    p.add_argument("--rows", type=int, default=24)
    p.add_argument("--count", type=int, default=4)
    p.add_argument("--max-tokens", type=int, default=16)
    p.add_argument("--wait-seconds", type=float, default=3.5)
    p.add_argument("--timeout", type=float, default=90)
    a = p.parse_args()
    key = os.environ.get(a.key_env) if a.key_env else None
    if a.key_env and not key:
        p.error("requested API key was not set")
    if not (1 <= a.max_tokens <= 4096 and a.rows >= a.count):
        p.error("use 1..4096 output tokens and at least as many items as questions")
    try:
        result = probe(base_url=a.base_url, model=a.model, api_key=key, allow_http=a.allow_http,
                       rounds=a.rounds, count=a.count, rows=a.rows, wait_seconds=a.wait_seconds,
                       timeout=a.timeout, max_tokens=a.max_tokens, profile=a.profile, usage=not a.no_usage)
        write_json(result)
    except OSError:
        p.error("probe I/O failed")
    except (TypeError, ValueError, OverflowError):
        p.error("check endpoint and probe limits")
    return int(any(item["error"] for row in result["records"] for item in row["items"]))


if __name__ == "__main__":
    raise SystemExit(main())
