"""Aggregate the supplied raw synthetic results without a model or a GPU."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median


def rows(file):
    return [json.loads(line) for line in file.read_text("utf-8").splitlines() if line.strip()]


def grouped(records, name):
    result = defaultdict(list)
    for r in records:
        result[r[name]].append(r)
    return result


def med(numbers):
    return round(median(numbers), 3)


def speed(records):
    result = {}
    for task, trials in grouped(records, "task").items():
        data = {}
        for mode, seq in grouped(trials, "mode").items():
            output = [r.get("predicted_n", r.get("output_tokens")) for r in seq]
            accepted = [r.get("draft_n_accepted", (r.get("stats") or {}).get("accepted_observed"))
                        for r in seq]
            times = [r["wall_ms"] for r in seq]
            data[mode] = dict(n=len(seq), generated_range=[min(output), max(output)],
                              same_stream=sum(r["same_stream"] for r in seq),
                              wall_ms=med(times), wall_range=[min(times), max(times)],
                              decode_ms=med([r.get("predicted_ms", r.get("decode_ms")) for r in seq]),
                              accepted=None if None in accepted else med(accepted))
        result[task] = data
    return result


def prefix(records):
    result = {}
    for mode, trials in grouped(records, "mode").items():
        items = [x for r in trials for x in r["items"]]
        if any(x["error"] for x in items):
            raise ValueError("failed request in input")
        followers = [x["value"]["cached_tokens"] for r in trials for x in r["items"][1:]]
        result[mode] = dict(batches=len(trials), median_wall_ms=med([r["elapsed_ms"] for r in trials]),
                            median_request_first_ms=med([x["first_ms"] for x in items]),
                            total_tokens=sum(x["value"]["output_tokens"] for x in items),
                            tokens_per_batch=[sum(i["value"]["output_tokens"] for i in r["items"])
                                              for r in trials],
                            followers=len(followers),
                            follower_cache_ge_300=None if None in followers else sum(c>=300 for c in followers),
                            follower_cache_tokens=sorted(set(c for c in followers if c is not None)))
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path, nargs="?", default=Path(__file__).resolve().parents[1]/"evidence")
    root = p.parse_args().directory
    results = {k:speed(rows(root / (k+".jsonl"))) for k in ("native", "cpu")}
    for k in ("prefix4", "prefix40", "prefix128", "fixed128"):
        if (root / (k+".jsonl")).exists():
            results[k] = prefix(rows(root / (k+".jsonl")))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
