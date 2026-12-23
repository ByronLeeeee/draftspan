# DraftSpan

[简体中文](README_ZH.md) · [Changelog](CHANGELOG.md) · [Porting](PORTING.md) · [Results](RESULTS.md) · [Reproduce](REPRODUCE.md) · [Measurements](evidence/) · [MIT license](LICENSE) · [Releases](https://github.com/ByronLeeeee/draftspan/releases)

DraftSpan provides two independent tools for document workloads.

- A request-local lookup proposes tokens from the original prompt, finds the source again after an edit, and limits draft length using previous acceptances and the verifier's position budget. The host model verifies every proposal.
- A client compares four ways of asking independent questions about the same material. Its purpose is to reduce the cost of processing a shared input prefix.

## DraftSpan Edit experiment

On a Colab A100, Edit reached **3.28× native 8/63 throughput** on three explicit substitutions with two-token MTP enabled in both modes (419.5 vs 127.8 tok/s). All six configurations generated the same 966 tokens on both passes. Free-form edits and copying did not show the same benefit. The experimental overlay is separate from the stable patch.

[Six-way results](experiments/a100/RESULTS.md) · [Build and reproduce](experiments/a100/README.md) · [Colab](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/experiments/a100/policy.ipynb)

## RTX 6000D results

### Regular edits (v5) on NInfer

**Repeated clause edits gained 79.7% and 80.7%** in two comparisons on one RTX 6000D. The [C++17 policy](include/regular_edits.hpp) looks for a Chinese bulk instruction, repeated rows and regular gaps between rejected drafts. It predicts the next edit, adjusts the window using observed verification time and looks for a unique suffix to resume copying.

A is the previous NInfer deployment with Edit and MTP. B adds v5. Both ran Qwen4-35B-A3B. Rates are tok/s for single requests or total tok/s for concurrent batches.

| Task | Initial A → B | Change | Repeat A → B | Change |
| --- | ---: | ---: | ---: | ---: |
| Repeated clause edits | 955.1 → 1,716.2 | +79.7% | 951.4 → 1,718.9 | +80.7% |
| Inventory row replacement | 765.6 → 1,162.7 | +51.9% | 766.3 → 1,161.7 | +51.6% |
| Verbatim copy | 4,908.6 → 4,932.7 | +0.5% | 4,901.2 → 4,930.7 | +0.6% |
| Same rewrite prompt ×4 | 4,161.4 → 3,231.7 | -22.3% | 3,560.1 → 4,092.3 | +14.9% |
| Four different rewrites | 2,471.1 → 2,503.7 | +1.3% | 2,770.7 → 2,417.4 | -12.8% |
| 8 edits | 6,640.2 → 6,506.2 | -2.0% | 6,424.6 → 6,783.2 | +5.6% |
| 8 questions | 1,334.9 → 1,354.2 | +1.4% | 1,308.9 → 1,336.3 | +2.1% |
| 4 edits + 4 questions | 2,718.2 → 2,707.5 | -0.4% | 2,771.3 → 2,758.4 | -0.5% |

Free rewrites varied even when the policy stayed inactive. The four different rewrites slowed by 12.8% in the repeat. Both comparisons shared the host with other work. These figures measure the integrated NInfer build. The portable header is opt-in and the llama.cpp patches retain their existing behavior.

[Results and limitations](RESULTS.md#regular-edits-v5) · [Integration and workloads](REPRODUCE.md#regular-edits-v5) · [Aggregate CSV](evidence/rtx6000d-v5.csv)

### DraftSpan Edit vs. the NInfer production baseline

On one RTX 6000D, **changing the city, party label and freight charge together reached 4.33× the baseline decode rate**. Both runs returned the same 831-token text. End-to-end time fell from **1.048 s to 0.275 s**. Eight concurrent edits gained **32.6%** in aggregate throughput.

On December 23, 2026, we compared the production `mix63` build of NInfer with the same build plus Edit on Qwen4-35B-A3B. Both used L1 lookup, dynamic windows, MTP, mixed batching, CUDA Graphs, NVFP4 KV and a host-resident NF4 lookup table. Edit applies explicit substitutions to a temporary copy used for drafting. The target model verifies against the original input.

| Workload | mix63 (tok/s) | With Edit (tok/s) | Rate change | Request or batch time (s) |
| --- | ---: | ---: | ---: | ---: |
| Long copy (3,351 output tokens) | 4,620.7 | 4,710.8 | +1.9% | 0.823 → 0.809 |
| Edit 3 of 48 clauses | 3,231.6 | 4,214.9 | +30.4% | 0.576 → 0.455 |
| Edit 24 of 48 clauses | 2,007.0 | 3,872.0 | +92.9% | 0.890 → 0.488 |
| Change city, party label and freight charge | 826.1 | 3,579.5 | +333.3% | 1.048 → 0.275 |
| Free-form edit | 838.8 | 846.9 | +1.0% | 1.038 → 1.025 |
| Open question | 366.5 | 380.9 | +3.9% | 1.421 → 1.366 |
| 8 edits | 4,437.6 | 5,884.7 | +32.6% | 1.009 → 0.761 |
| 8 questions | 1,200.4 | 1,310.3 | +9.2% | 1.280 → 1.172 |
| 4 edits and 4 questions | 2,032.5 | 2,091.6 | +2.9% | 1.481 → 1.439 |

[Single-pass measurements](evidence/rtx6000d-edit.csv). After warmup, each build served 30 synthetic requests directly with zero prefix cache hits. Single-request rates use output tokens minus one divided by decode seconds. Concurrent rates use all output tokens divided by batch wall time including prefill. Small differences need more runs to establish a trend.

Copy and edit outputs matched across builds. Open answers differed. Both builds produced 23 target city mentions for 24 requested changes. In the mixed batch, mean time to first token rose from 112.3 to 124.7 ms.

### Earlier NInfer prototype measurements

On a single **NVIDIA RTX 6000D** running **Qwen4-35B-A3B**, long document copying gained **51.0%** in decode speed for one request and **108.5%** in aggregate throughput for two concurrent requests. Eight questions about the same 32K input finished in **1.72 seconds**, down from **5.64 seconds**.

These measurements come from the **NInfer prototype**. The baseline already used prompt lookup, nearby matching and MTP. The combined configuration allowed longer drafts after sustained matches, shared verification capacity across the batch and coordinated requests with a common prefix. The [portable llama.cpp results](#portable-cpu-results) below were measured separately on a CPU.

| Workload | Paired batches | Baseline | Optimized | Change |
| --- | ---: | ---: | ---: | ---: |
| Copy, equal output budget reached | 5/11 | 3,109 tok/s | 4,693 tok/s | **+51.0%** |
| Edit, two insertions | 54/54 | 2,633 tok/s | 3,323 tok/s | **+26.2%** |
| 2 concurrent copies | 6/6 | 2,917 tok/s | 6,083 tok/s | **+108.5%** |
| 4 concurrent copies | 6/6 | 4,521 tok/s | 8,153 tok/s | **+80.3%** |
| 4 concurrent edits | 8/8 | 3,701 tok/s | 5,162 tok/s | **+39.5%** |
| 8 concurrent edits | 8/8 | 3,769 tok/s | 5,038 tok/s | **+33.7%** |
| 4 edits plus 4 questions | 8/8 | 1,787 tok/s | 2,188 tok/s | **+22.4%** |
| Shared 32K input, first 8 questions, batch time | 4/4 | 5.641 s | 1.715 s | **−69.6%** |
| Same 8 questions, time to first token | 4/4 | 4.462 s | 1.084 s | **−75.7%** |

Single requests use decode rate. Concurrent requests use total output divided by batch wall time, including queueing and prefill. The last two rows show mean times. Both builds reached the same cap in 5 of 11 copy pairs, totaling 32,768 output tokens per build in that subset. All 54 edit pairs had equal output lengths. Decode rates fell by 1.0% for general chat and 1.4% for open analysis. These tests measured performance only.

Across both runs, each build served 1,267 synthetic requests in 463 paired batches. See the [aggregate CSV](evidence/rtx6000d.csv) and [methods and ablation](RESULTS.md#rtx-6000d).

## Quick start

[Open the Qwen4 A100 benchmark in Colab](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/notebooks/draftspan_colab_qwen4_35b_a3b.ipynb) (English examples). It compares plain decoding, stock 8/63, the default DraftSpan ramp and `--spec-l1-fast` on one patched server binary. The suite includes a 32K-token source with up to 8K generated tokens, five edit densities across 32 clauses, and 2, 4 and 8 concurrent clients. Compare single-request decode speed separately from aggregate throughput measured over batch wall time. The model download is about 38.4 GB and the run consumes Colab compute units.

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

The default wait for `first` and `complete` is bounded at 3.5 seconds. Failure of the leader also opens the gate. The client preserves result order. Missing cache counters remain unknown. The probe records time from batch arrival and suppresses its ranking on errors, filtered responses, reasoning alone, missing usage, or a difference in input or output volume over 5% of the largest batch. See [the SDK example](examples/agent.py) for integration.

The client retains any text received before `content_filter` and reports the finish reason. A completed stream with reasoning alone returns empty text. Reasoning is discarded. The client requires a supported finish reason and `[DONE]`.

### Native inference

Use the [current patch](patches/llama.cpp-7b923e60-l1.patch) for v1.2.0. We also checked it against [this master snapshot](https://github.com/ggml-org/llama.cpp/commit/b580dc116e822c85138c7dfcfc396ec60645cb23). The [legacy patch](patches/llama.cpp-fe8156f78-l1.patch) bundled with DraftSpan v0.1.1 targets `fe8156f78` for the original CPU benchmarks. Apply only one patch.

The newer source includes [Qwen4 support](https://github.com/ggml-org/llama.cpp/pull/33626). Qwen4 GPU inference with DraftSpan on llama.cpp remains untested.

Use a clean checkout of [llama.cpp v1.2.0 (7b923e60)](https://github.com/ggml-org/llama.cpp/tree/7b923e60af99239b876f33c192b736623ab573cf). Run the following from that checkout with the paths adjusted.

```sh
git apply --check /path/to/draftspan/patches/llama.cpp-7b923e60-l1.patch
git apply /path/to/draftspan/patches/llama.cpp-7b923e60-l1.patch
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_BUILD_UI=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF
cmake --build build --config Release --target llama-server --parallel 2
build/bin/llama-server -m /path/to/model.gguf --host 127.0.0.1 --alias demo -np 1 --spec-type ngram-simple --spec-ngram-simple-size-n 8 --spec-ngram-simple-size-m 15 --spec-l1-positions 16
```

The new option defaults to zero, preserving stock lookup. A positive budget enables the alternative proposer under `ngram-simple`. It uses eight committed IDs to enter a copy and at least four to relocate near a confirmed position. The row budget includes an anchor. A miss leaves the next configured drafter available. The host owns sampling, rollback, stop conditions and cache state. Recheck all contracts before using a different commit.

For a custom verifier, see [the C++ header](include/l1_lookup.hpp) and [standalone tests](tests/native.cpp). Allocate one lookup per active sequence. Call `begin` for each new request, `accept` after verification and `end` on release. Count physical padding against capacity. Other examples cover [llama-cpp-python 0.3.16](examples/llama_lookup.py) and a [Transformers 4.46.3 CPU adapter](checks/check_transformers.py) for single greedy requests. The latter uses a version-specific internal hook.

## Portable CPU results

Tests used SmolLM2 135M Q8_0 on a Windows CPU. On one 320-token continuation with the opening supplied, median time decreased from 4.963 s without drafts to 2.768 s with DraftSpan. Default lookup took 2.972 s. Stock lookup configured with N=8 and K up to 63 led at 2.531 s. Evaluate tuned native lookup before adopting an engine patch.

For four questions about one input, serial requests cut median batch time by 43.6% at 16 tokens per answer. At a fixed 128 tokens per answer they took 8.9% longer despite the same cache hit count. Compare on your actual output lengths. See the [raw runs](evidence/) and [reproduction commands](REPRODUCE.md).

## License

DraftSpan uses the [MIT license](LICENSE). The [original llama.cpp MIT notice](patches/llama.cpp-LICENSE.txt) accompanies the patch.
