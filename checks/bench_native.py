"""Compare the patched server's default, stock ngram-simple and opt-in L1."""
import argparse
from collections import Counter
import hashlib
import http.client
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlsplit

from bench_prefix import local_server, verify, TARGET, SHA256


def chat(q):
    return "<|im_start|>user\n" + q + "<|im_end|>\n<|im_start|>assistant\n"


def numbers(n, gaps=False):
    return " ".join("XX" if gaps and i in (21, 41) else str(i) for i in range(1, n+1))


CASES = {
    "copy": (chat("Copy these numbers exactly, without additional text:\n" + numbers(106)), 320),
    "copy_long": (chat("Copy these numbers exactly, without additional text:\n" + numbers(160)), 320),
    "prefix": (numbers(135) + "\n" + numbers(8), 320),
    "edit": (chat("Copy this list but replace 21 with XX and 41 with YY:\n" + numbers(106)), 192),
    "gap": (numbers(108, True) + "\n" + numbers(8), 192),
    "open": (chat("Explain how mountains form and what causes them to erode."), 96),
}
MODES = ["plain", "stock", "stock15", "stock63", "l1"]
SPEC = ["--spec-type", "ngram-simple"]
ARGS = {
    "plain": [], "stock": SPEC,
    "stock15": SPEC + ["--spec-ngram-simple-size-n", "8", "--spec-ngram-simple-size-m", "15"],
    "stock63": SPEC + ["--spec-ngram-simple-size-n", "8", "--spec-ngram-simple-size-m", "63"],
}
ARGS["l1"] = ARGS["stock63"] + ["--spec-l1-positions", "256"]


def completion(url, prompt, limit, *, grammar=None):
    host = urlsplit(url)
    body = dict(prompt=prompt, n_predict=limit, seed=1, temperature=0, repeat_penalty=1.0,
                stream=False, cache_prompt=False, return_tokens=True)
    if grammar:
        body["grammar"] = grammar
    httpc = http.client.HTTPConnection(host.hostname, host.port, timeout=90)
    try:
        start = time.perf_counter()
        httpc.request("POST", "/completion", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with httpc.getresponse() as response:
            result = json.load(response)
            if response.status != 200:
                raise RuntimeError("completion returned " + str(response.status))
        elapsed = time.perf_counter() - start
    finally:
        httpc.close()
    timing = result["timings"]
    if timing["cache_n"] != 0 or result["truncated"] or not timing["predicted_n"]:
        raise RuntimeError("unexpected cache, context truncation or empty result")
    row = {k: timing.get(k, 0) for k in ["prompt_n", "prompt_ms", "predicted_n", "predicted_ms",
                                        "draft_n", "draft_n_accepted", "cache_n"]}
    row.update(limit=limit, wall_ms=round(elapsed*1000, 3), stop=result["stop_type"])
    return row, (result.get("tokens") or result["content"])


def trace(binary):
    # Only for the four synthetic examples. Discard debug output after
    # extracting width counts. Never run with private prompts.
    result = {}
    for name, case in CASES.items():
        with tempfile.TemporaryFile() as log:
            with local_server(binary, ARGS["l1"], parallel=1, diagnostics=log) as url:
                item, _ = completion(url, *case)
                time.sleep(.15)
            log.seek(0)
            matches = re.findall(rb"L1 draft k=(\d+) nearby=(\d+) rows=(\d+)", log.read())
        widths = Counter(int(k) for k, _, _ in matches)
        result[name] = dict(widths=dict(widths), nearby=sum(int(s) for _, s, _ in matches),
                            proposed=item["draft_n"], accepted=item["draft_n_accepted"])
        if sum(k*n for k, n in widths.items()) != item["draft_n"]:
            raise RuntimeError("trace did not account for all proposed tokens")
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--server", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--trace", action="store_true")
    args = p.parse_args()
    verify(TARGET)
    if args.trace:
        record = trace(args.server)
        print(record)
        with args.out.open("x", encoding="utf-8") as f:
            print(json.dumps(record, indent=2), file=f)
        return
    reference = {}
    with args.server.open("rb") as b:
        build = hashlib.file_digest(b, "sha256").hexdigest()
    with args.out.open("x", encoding="utf-8") as f:
        for r in range(args.rounds):
            i = r % len(MODES)
            for mode in MODES[i:] + MODES[:i]:
                with local_server(args.server, ARGS[mode], parallel=1) as url:
                    completion(url, "An unrelated warmup. The largest country is", 12)
                    for name, case in CASES.items():
                        row, stream = completion(url, *case)
                        if name not in reference:
                            assert mode == "plain"
                            reference[name] = stream
                        row.update(trial=r, task=name, mode=mode, same_stream=stream == reference[name],
                                   model_sha256=SHA256, server_sha256=build)
                        print(json.dumps(row), file=f, flush=True)
                        print(r, mode, name, row["predicted_n"], row["wall_ms"],
                              row["draft_n_accepted"], row["same_stream"], flush=True)


if __name__ == "__main__":
    main()
