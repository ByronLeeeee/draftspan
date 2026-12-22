"""Exercise both the built-in and custom assisted-generation paths on Pythia."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

from fetch_pythia import FILES, ROOT, REV, check
from l1_portable.transformers import L1GenerationMixin

INPUTS = {
    "sequence": " ".join(str(i) for i in range(1, 61)) + "\n1 2 3 4 5",
    "repeat": ("The quick brown fox jumps over the lazy dog.\n" * 8),
    "repeat_word": (" test" * 64),
    "open": "A mountain forms when",
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    for name in FILES:
        check(ROOT / name)
    import torch
    import transformers
    from transformers import AutoTokenizer, GPTNeoXForCausalLM
    torch.set_num_threads(2)
    print("Transformers", transformers.__version__, "PyTorch", torch.__version__, flush=True)

    class ModelWithL1(L1GenerationMixin, GPTNeoXForCausalLM):
        pass

    tokenizer = AutoTokenizer.from_pretrained(ROOT, trust_remote_code=False, local_files_only=True)
    model = ModelWithL1.from_pretrained(ROOT, local_files_only=True, use_safetensors=True,
                                      attn_implementation="eager", torch_dtype=torch.float32).eval()
    data = []
    with torch.inference_mode():
        for name, text in INPUTS.items():
            ids = tokenizer(text, return_tensors="pt").input_ids
            limit = 64
            params = dict(input_ids=ids, attention_mask=torch.ones_like(ids), max_new_tokens=limit,
                          do_sample=False, num_beams=1, pad_token_id=tokenizer.eos_token_id)
            ordinary = model.generate(**params)
            builtin = model.generate(**params, prompt_lookup_num_tokens=7, max_matching_ngram_size=8)
            custom, counters = model.generate_l1(ids, max_new_tokens=limit, max_k=7)
            after = model.generate(**params)
            row = dict(task=name, input_tokens=ids.shape[-1], generated=custom.shape[-1]-ids.shape[-1],
                       model_revision=REV, torch=torch.__version__, transformers=transformers.__version__,
                       stats=asdict(counters), same_stream=torch.equal(ordinary, custom),
                       plain_after_request=torch.equal(ordinary, after),
                       stock_same_stream=torch.equal(ordinary, builtin))
            data.append(row)
            print(name, counters.proposed, counters.accepted_observed, row["same_stream"], flush=True)
    with args.out.open("x", encoding="utf-8") as f:
        for row in data:
            print(json.dumps(row), file=f)


if __name__ == "__main__":
    main()
