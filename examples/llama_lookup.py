"""Small, single-request demo using the model's own completion loop."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from llama_cpp import Llama

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from l1_portable.llama import LlamaLookup


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path, help="local text GGUF")
    p.add_argument("--prompt-file", type=Path, help="UTF-8 raw completion prompt")
    p.add_argument("--max-k", type=int, choices=[2, 4, 7, 15, 31, 63], default=7)
    p.add_argument("--max-new", type=int, default=96)
    p.add_argument("--ctx", type=int, default=768)
    args = p.parse_args()
    text = args.prompt_file.read_text("utf-8-sig") if args.prompt_file else (
        " ".join(str(i) for i in range(1, 51)) + "\n1 2 3 4 5")
    lookup = LlamaLookup(max_k=args.max_k)
    model = Llama(model_path=str(args.model), draft_model=lookup, logits_all=True,
                  n_ctx=args.ctx, n_batch=128, n_gpu_layers=0, n_threads=2,
                  n_threads_batch=2, verbose=False)
    try:
        ids = model.tokenize(text.encode(), add_bos=True)
        model.reset()
        with lookup.request(ids, max_new_tokens=args.max_new, context_size=model.n_ctx(),
                            n_batch=model.n_batch) as stats:
            result = model.create_completion(prompt=ids, max_tokens=args.max_new,
                                             temperature=0, repeat_penalty=1, stream=False)
        output = dict(text=result["choices"][0]["text"], stats=asdict(stats))
        sys.stdout.buffer.write((json.dumps(output, ensure_ascii=False) + "\n").encode())
    finally:
        model.close()


if __name__ == "__main__":
    main()
