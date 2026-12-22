"""Actual CPU decoding only. Synthetic inputs, no network. Run from source root."""
import argparse
from contextlib import nullcontext
from dataclasses import asdict
import json
from pathlib import Path
import platform
import sys
import time
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from l1_portable.llama import LlamaLookup
import llama_cpp
from llama_cpp import Llama
from llama_cpp.llama_speculative import LlamaPromptLookupDecoding
from fetch_model import TARGET, SHA256, verify


def chat(q):
    return "<|im_start|>user\n" + q + "<|im_end|>\n<|im_start|>assistant\n"


numbers = " ".join(str(i) for i in range(1, 107))
CASES = {
    "copy": (chat("Copy these numbers exactly, without additional text:\n" + numbers), 240),
    "edit": (chat("Copy this list but replace 21 with XX and 41 with YY:\n" + numbers), 192),
    "open": (chat("Explain how mountains form and what causes them to erode."), 96),
}
MODES = ["native", "logits", "builtin", "builtin15", "l1-15", "l1-63"]


def create(mode):
    draft = None
    if mode == "builtin":
        draft = LlamaPromptLookupDecoding()
    if mode == "builtin15":
        draft = LlamaPromptLookupDecoding(max_ngram_size=8, num_pred_tokens=15)
    if mode.startswith("l1-"):
        draft = LlamaLookup(max_k=int(mode.split("-")[1]))
    return Llama(model_path=str(TARGET), draft_model=draft, logits_all=mode != "native",
                 n_gpu_layers=0, n_ctx=768, n_batch=128, n_threads=2,
                 n_threads_batch=2, seed=1, verbose=False), draft


def run(m, draft, text, limit):
    prompt = m.tokenize(text.encode(), add_bos=True, special=True)
    assert len(prompt) + limit <= m.n_ctx()
    m.reset()
    start = time.perf_counter()
    ctx = (draft.request(prompt, max_new_tokens=limit, context_size=m.n_ctx(), n_batch=m.n_batch)
           if isinstance(draft, LlamaLookup) else nullcontext())
    ids = []
    first = None
    with ctx as stats:
        it = m.generate(prompt, temp=0, repeat_penalty=1.0)
        try:
            for t in it:
                if t == m.token_eos():
                    break
                if first is None:
                    first = time.perf_counter()
                ids.append(int(t))
                if len(ids) >= limit:
                    break
        finally:
            it.close()
    end = time.perf_counter()
    if not ids or (stats and stats.bypassed):
        raise RuntimeError("unusable output or incompatible callback")
    return ids, dict(input_tokens=len(prompt), output_tokens=len(ids), limit=limit,
                     ttft_ms=round((first-start)*1e3, 3), wall_ms=round((end-start)*1e3, 3),
                     decode_ms=round((end-first)*1e3, 3), stats=asdict(stats) if stats else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    verify(TARGET)
    if llama_cpp.__version__ != "0.3.16":
        warnings.warn("Recheck the draft callback contract for this version")
    reference = {}
    with args.out.open("x", encoding="utf-8") as f:
        for r in range(args.rounds):
            j = r % len(MODES)
            for mode in MODES[j:] + MODES[:j]:
                m, draft = create(mode)
                try:
                    run(m, draft, "1 2 3 4 5 6 7 8 9 10\n1 2", 24)
                    for name, (s, limit) in CASES.items():
                        ids, row = run(m, draft, s, limit)
                        if name not in reference:
                            assert mode == "native"
                            reference[name] = ids
                        row.update(task=name, mode=mode, trial=r, same_stream=ids == reference[name],
                                   model_sha256=SHA256, python=platform.python_version(),
                                   llama_cpp_python=llama_cpp.__version__)
                        print(json.dumps(row), file=f, flush=True)
                        print(r, mode, name, len(ids), row["same_stream"], row["wall_ms"],
                              row["stats"] and row["stats"]["accepted_observed"], flush=True)
                finally:
                    m.close()


if __name__ == "__main__":
    main()
