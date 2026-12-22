"""Cold-prefix trials on a temporary, local, CPU-only llama-server."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from l1_portable.chat import chat_batch
from fetch_model import TARGET, SHA256, verify


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def local_server(binary, extra=(), *, parallel=4, diagnostics=None):
    port = free_port()
    args = [str(binary.resolve()), "-m", str(TARGET), "--alias", "demo", "--host", "127.0.0.1",
            "--port", str(port), "-c", "4096", "-np", str(parallel), "-ngl", "0", "--threads", "2",
            "--threads-batch", "2", "--cache-ram", "64", "--cache-prompt",
            "--kv-unified", "--cache-idle-slots", "--offline", "--no-webui",
            "--no-mmproj", *(["--log-disable"] if diagnostics is None else ["-lv", "5"]), *extra]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LLAMA_ARG_", "HF_"))}
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=diagnostics if diagnostics else subprocess.DEVNULL, env=env,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
        try:
            until = time.monotonic() + 75
            while child.poll() is None and time.monotonic() < until:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    conn.request("GET", "/health")
                    if conn.getresponse().status == 200:
                        break
                except (OSError, http.client.HTTPException):
                    pass
                finally:
                    conn.close()
                time.sleep(.1)
            else:
                raise RuntimeError("local server failed to start, check supported options")
            yield "http://127.0.0.1:" + str(port) + "/v1"
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def trial(binary, mode, wait, limit=16, fixed=False):
    with local_server(binary, ["--ignore-eos"] if fixed else []) as url:
        warm = chat_batch(base_url=url, model="demo", material="An unrelated warmup.",
                          questions=["Write the word apple."], max_tokens=6)
        if warm.items[0].error:
            raise RuntimeError(warm.items[0].error)
        text = "\n".join("Item %s: read a book at desk %s." % (i, i + 10) for i in range(1, 25))
        questions = ["For item %s, explain the task and location." % i for i in (5, 7, 8, 9)]
        batch = chat_batch(base_url=url, model="demo", material=text, questions=questions,
                           mode=mode, max_tokens=limit, wait_seconds=wait, parallel=4)
        data = asdict(batch)
        for row in data["items"]:
            if row["error"]:
                raise RuntimeError(row["error"])
            row["value"].pop("text")
        return data


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--server", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--rounds", type=int, default=4)
    p.add_argument("--wait", type=float, default=3.5)
    p.add_argument("--max-tokens", type=int, default=16)
    p.add_argument("--modes", choices=["direct", "first", "complete", "serial"], nargs="+",
                   default=["direct", "first", "complete", "serial"])
    p.add_argument("--fixed", action="store_true", help="synthetic controls only: use --ignore-eos")
    args = p.parse_args()
    verify(TARGET)
    modes = args.modes
    with args.out.open("x", encoding="utf-8") as f:
        for r in range(args.rounds):
            i = r % len(modes)
            for mode in modes[i:] + modes[:i]:
                row = trial(args.server, mode, args.wait, args.max_tokens, args.fixed)
                if args.fixed:
                    row["forced_budget"] = args.max_tokens
                row.update(trial=r, mode=mode, wait_seconds=args.wait, model_sha256=SHA256)
                print(json.dumps(row), file=f, flush=True)
                print(r, mode, row["release"], row["elapsed_ms"],
                      [x["value"]["cached_tokens"] for x in row["items"]], flush=True)


if __name__ == "__main__":
    main()
