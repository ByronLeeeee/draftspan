# DraftSpan

[中文](README.md) · [Results](RESULTS.md) · [Measurements](evidence/) · [Releases](https://github.com/ByronLeeeee/draftspan/releases)

DraftSpan provides two independent tools for document workloads.

- A request-local lookup proposes tokens from the original prompt, finds the source again after an edit, and limits draft length using previous acceptances and the verifier's position budget. The host model verifies every proposal.
- A client compares four ways of asking independent questions about the same material. Its purpose is to reduce the cost of processing a shared input prefix.

## Quick start

The standard client needs Python 3.10 or later. Reproduction scripts use Python 3.11. The Python module retains its original name, `l1_portable`.

```sh
git clone https://github.com/ByronLeeeee/draftspan.git
cd draftspan
python -m pip install .
python -B -m unittest discover -s tests -v
python checks/summarize.py
```

The tests use local fixtures. The summary reads the included synthetic benchmark records. Neither command downloads weights. Some tests require NumPy and are skipped if it is missing.

### Shared inputs

For a trusted streaming Chat Completions endpoint, use a separate batch for each user, task, model and identical prefix. The sample JSON contains a fictional shipping record.

```sh
draftspan examples/questions.json --base-url http://127.0.0.1:8080/v1 --model demo --mode direct --metrics-only
draftspan-probe --base-url http://127.0.0.1:8080/v1 --model demo --count 4 --rounds 1 --rows 24 --max-tokens 16
```

Replace the model alias and API root. Pass `--key-env MY_API_KEY` to read credentials from that environment variable. The synthetic probe above sends 16 requests. Running against a paid endpoint can incur charges. The normal client sends the supplied material to that endpoint. Use `--metrics-only` to omit answers from stdout.

| Mode | When do the other questions start? |
| --- | --- |
| `direct` | Immediately, subject to the concurrency limit |
| `first` | After the first meaningful text or reasoning delta |
| `complete` | After the first stream finishes |
| `serial` | One request at a time |

The default wait for `first` and `complete` is bounded at 3.5 seconds. Failure of the leader also opens the gate. The client preserves result order. Missing cache counters remain unknown. The probe records time from batch arrival and suppresses its ranking on errors, missing usage, or a difference in input or output volume over 5% of the largest batch. See [the SDK example](examples/agent.py) for integration.

### Native inference

Use a clean checkout of [llama.cpp fe8156f78](https://github.com/ggml-org/llama.cpp/tree/fe8156f789011f6ea0baf6917ea09f88b89d9554). Run the following from that checkout with the paths adjusted.

```sh
git apply --check /path/to/draftspan/patches/llama.cpp-fe8156f78-l1.patch
git apply /path/to/draftspan/patches/llama.cpp-fe8156f78-l1.patch
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_BUILD_UI=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF
cmake --build build --config Release --target llama-server --parallel 2
build/bin/llama-server -m /path/to/model.gguf --host 127.0.0.1 --alias demo -np 1 --spec-type ngram-simple --spec-ngram-simple-size-n 8 --spec-ngram-simple-size-m 15 --spec-l1-positions 16
```

The new option defaults to zero, preserving stock lookup. A positive budget enables the alternative proposer under `ngram-simple`. It uses eight committed IDs to enter a copy and at least four to relocate near a confirmed position. The row budget includes an anchor. A miss leaves the next configured drafter available. The host owns sampling, rollback, stop conditions and cache state. Recheck all contracts before using a different commit.

For a custom verifier, see [the C++ header](include/l1_lookup.hpp) and [standalone tests](tests/native.cpp). Allocate one lookup per active sequence. Call `begin` for each new request, `accept` after verification and `end` on release. Count physical padding against capacity. Other examples cover [llama-cpp-python 0.3.16](examples/llama_lookup.py) and a [Transformers 4.46.3 CPU adapter](checks/check_transformers.py) for single greedy requests. The latter uses a version-specific internal hook.

## What the tests showed

Tests used SmolLM2 135M Q8_0 on a Windows CPU. On one 320-token continuation with the opening supplied, median time decreased from 4.963 s without drafts to 2.768 s with DraftSpan. Default lookup took 2.972 s. Stock lookup configured with N=8 and K up to 63 led at 2.531 s. Evaluate tuned native lookup before adopting an engine patch.

For four questions about one input, serial requests cut median batch time by 43.6% at 16 tokens per answer. At a fixed 128 tokens per answer they took 8.9% longer despite the same cache hit count. Compare on your actual output lengths. See the [raw runs](evidence/) and [reproduction commands](REPRODUCE.md).

The [upstream MIT notice](patches/llama.cpp-LICENSE.txt) covers llama.cpp. No redistribution license has been selected for the new DraftSpan code.
