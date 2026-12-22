"""Routing diagnostics only. No timings from these calls enter speed comparisons."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import re
import tempfile
from threading import Barrier
import time

from bench_native import ARGS, CASES, TARGET, completion, local_server, numbers, verify


def exercise(binary, *, mixed):
    budget = 32 if mixed else 64
    count = 4 if mixed else 1
    options = ARGS["stock63"] + ["--spec-l1-positions", str(budget)]
    with tempfile.TemporaryFile() as diagnostics:
        with local_server(binary, options, parallel=count, diagnostics=diagnostics) as url:
            if mixed:
                barrier = Barrier(4)
                def worker(name):
                    barrier.wait(15)
                    row, _ = completion(url, *CASES[name])
                    return row["draft_n"], row["draft_n_accepted"]
                with ThreadPoolExecutor(4) as pool:
                    stats = list(pool.map(worker, ["copy", "prefix", "gap", "open"]))
            else:
                # Make the backend itself enforce two insertions via an ordinary
                # grammar. This isolates re-entry without relying on model quality.
                text = numbers(90)
                edited = text.replace(" 21 ", " 21 XX ").replace(" 41 ", " 41 YY ")
                grammar = "root ::= " + json.dumps(edited) + "\n"
                row, _ = completion(url, "Copy the numbers below.\n" + text + "\n", 310, grammar=grammar)
                stats = [(row["draft_n"], row["draft_n_accepted"])]
            time.sleep(.2)
        diagnostics.seek(0)
        events = [(int(k), int(near), int(rows)) for k, near, rows in re.findall(
            rb"L1 draft k=(\d+) nearby=(\d+) rows=(\d+)", diagnostics.read())]
    if not events or sum(k for k, _, _ in events) != sum(n for n, _ in stats):
        raise RuntimeError("proposals not fully accounted for")
    peak = max((k+1)*rows for k, _, rows in events)
    if peak > budget:
        raise RuntimeError("exceeded declared L1 positions")
    # One log event per drafted sequence per round, not per complete batch.
    return dict(budget=budget, per_request_proposed_accepted=stats, max_rectangular_slots=peak,
                nearby=sum(n for _, n, _ in events),
                per_row_shapes=Counter(f"{rows} rows K={k}" for k, _, rows in events))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--server", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    verify(TARGET)
    report = {mode: exercise(args.server, mixed=(mode == "mixed"))
              for mode in ["forced_insert", "mixed"]}
    print(report)
    with args.out.open("x", encoding="utf-8") as f:
        print(json.dumps(report, indent=2), file=f)


if __name__ == "__main__":
    main()
