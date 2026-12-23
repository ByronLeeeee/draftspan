# Reproducing the portable benchmarks

[简体中文](REPRODUCE_ZH.md) · [Overview](README.md) · [Results](RESULTS.md)

<a id="regular-edits-v5"></a>

## Regular edits (v5)

Generate the [synthetic workload](examples/regular_workloads.py) with Python 3.10 or newer. Each JSONL line describes a batch of OpenAI-compatible chat request bodies. Send the requests in each batch concurrently, wait for all responses before the next batch and exclude both warmups. Run A, B, B, A with prefix reuse off. See [rates and controls](RESULTS.md#regular-edits-v5) and the [CSV](evidence/rtx6000d-v5.csv). The private NInfer build and logs are required for exact engine replay.

```sh
python examples/regular_workloads.py > workloads.jsonl
cmake -S tests -B build/native -DCMAKE_BUILD_TYPE=Debug
cmake --build build/native --config Debug
ctest --test-dir build/native -C Debug --output-on-failure
```

The [C++17 header](include/regular_edits.hpp) exposes the policy independently of the target runtime. Compile with UTF-8 source and execution character sets. [Native tests](tests/regular_edits.cpp) show the calls.

1. Create one `l1_portable::RegularEdits` per text request from the first 768 decoded tokens of the latest user turn, including the literal `user\n` prefix. Destroy it on release, cancellation or context shift. The first line must contain a supported Chinese operation and scope. The classifier inspects up to 16 complete body lines of at least 24 bytes, looking for six or more similar lines covering at least two thirds of the sample. Other languages, trailing instructions and irregular layouts may miss the gate.
2. After a successful single-lane copy verification, call `observe(pos, k, used, elapsed_us)`. Count output tokens before the round and accepted draft tokens only. Measure host time from proposal start to the commit callback. A pair of similar rejection intervals predicts the next boundary. No extra GPU synchronization is needed.
3. After sustained copying, use `choose(count, maximum)` to select a measured width among 7, 15, 31 and 63. Check the returned width against the current graph and position budget. Retain the host proposal if the selected width is unavailable.
4. After a miss call `recover(source, output, miss, center, grant, fallback)` with token arrays, the output position of the last miss, projected source cursor, allowed draft count and ordinary suffix match length. A unique match within 96 or 1,536 tokens can resume copying. On `generate` use normal generation or MTP. On `normal` keep the host policy. Verify one proposal and commit only accepted state. Mixed batches keep the host policy.

## DraftSpan Edit experiment

On a Colab A100, Edit reached **3.28× native 8/63 throughput** on three explicit substitutions with two-token MTP enabled in both modes (419.5 vs 127.8 tok/s). All six configurations generated the same 966 tokens on both passes. Free-form edits and copying did not show the same benefit. The experimental overlay is separate from the stable patch.

[Six-way results](experiments/a100/RESULTS.md) · [Build and reproduce](experiments/a100/README.md) · [Colab](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/experiments/a100/policy.ipynb)

These steps cover the portable implementation. For the RTX 6000D prototype, see the [NInfer methodology](RESULTS.md#rtx-6000d) and [aggregate measurements](evidence/rtx6000d.csv).

Use the [fe8156f78 patch](patches/llama.cpp-fe8156f78-l1.patch) for the historical CPU results. For a new integration use the [v1.2.0 patch](patches/llama.cpp-7b923e60-l1.patch).

## Current patch compatibility

[Upstream CI](https://github.com/ByronLeeeee/draftspan/actions/runs/51223151700) built `llama-server` from the unmodified v1.2.0 base plus the current patch on Linux and checked `--spec-l1-positions`. The master and legacy jobs check application, reverse application and header equality. The workflow runs on changes to patches, headers or the workflow itself, and supports manual runs.

A separate Windows CPU check used [b580dc11](https://github.com/ggml-org/llama.cpp/commit/b580dc116e822c85138c7dfcfc396ec60645cb23) with the SmolLM2 model below. Plain decoding, native 8/63 and DraftSpan matched on each of `prefix`, `open`, `copy` and `gap`. Run `python checks/exercise_native.py --server /path/to/llama-server --out exercise-master.json` to check recovery and capacity. We observed two nearby recoveries after two forced insertions and a peak of 32 positions with four requests and a budget of 32.

CMake 4.3 used `-DCMAKE_UNITY_BUILD_RELOCATABLE=ON` for a non-ASCII path. MSVC 19.35 hit C1001 in upstream `common/peg-parser.h`. The local test checkout spelled `through(content, { { delimiter } })` as `through(content, std::initializer_list<common_peg_until_branch>{common_peg_until_branch{delimiter}})`. The distributed patch excludes this compiler workaround. The timing reproduction steps below use the legacy version.

## Setup

1. Run commands from the repository root. Use Python 3.11 for the benchmarks, which call `hashlib.file_digest`. The client and core policy support Python 3.10 or later. Run `python -B -m unittest discover -s tests -v` for unit and loopback tests. Optional callback tests skip without NumPy.
2. Review the [SmolLM2 135M Instruct GGUF](https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/blob/main/SmolLM2-135M-Instruct-Q8_0.gguf) model. Run `python checks/fetch_model.py` to download one 144,811,360 byte file from Hugging Face and verify its SHA-256, or place the verified file under its original name in `checks/`. The llama.cpp benchmarks then run offline.
3. Build a stock server from a clean [llama.cpp fe8156f78](https://github.com/ggml-org/llama.cpp/tree/fe8156f789011f6ea0baf6917ea09f88b89d9554) checkout. In a separate checkout at `checks/upstream`, apply the legacy patch at the same commit. Keep both builds separate from live services.

We used these options for the patched Windows build. On Linux choose a local generator and set `-DCMAKE_BUILD_TYPE=Release`. Measure other toolchains, operating systems and hardware independently.

```powershell
cmake -S checks/upstream -B checks/build -G "Visual Studio 17 2022" -A x64 -DBUILD_SHARED_LIBS=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_UI=OFF -DLLAMA_OPENSSL=OFF -DGGML_NATIVE=OFF -DGGML_CUDA=OFF -DGGML_OPENMP=OFF -DGGML_BLAS=OFF -DGGML_CCACHE=OFF -DLLAMA_BUILD_NUMBER=10509 -DLLAMA_BUILD_COMMIT=fe8156f78
cmake --build checks/build --config Release --target llama-server --parallel 1
```

## Run the benchmarks

Replace the stock server path and adjust the patched executable path for your platform. Run the commands sequentially to avoid CPU contention.

```sh
python -B checks/bench_prefix.py --server /path/to/stock/llama-server --rounds 4 --out prefix-new.jsonl
python -B checks/bench_prefix.py --server /path/to/stock/llama-server --rounds 4 --max-tokens 40 --modes direct serial --out prefix-mid-new.jsonl
python -B checks/bench_prefix.py --server /path/to/stock/llama-server --rounds 4 --max-tokens 128 --modes direct serial --out prefix-long-new.jsonl
python -B checks/bench_prefix.py --server /path/to/stock/llama-server --rounds 4 --max-tokens 128 --modes direct serial --fixed --out fixed-long-new.jsonl
python -B checks/exercise_native.py --server checks/build/bin/Release/llama-server.exe --out exercise-new.json
python -B checks/bench_native.py --server checks/build/bin/Release/llama-server.exe --trace --out trace-new.json
python -B checks/bench_native.py --server checks/build/bin/Release/llama-server.exe --rounds 5 --out native-new.jsonl
python -B checks/bench_draft.py --rounds 6 --out python-new.jsonl
```

Each script requires a fresh output filename. The first seven commands start and stop their own loopback servers and send synthetic material only. The last requires llama-cpp-python 0.3.16 and NumPy.

### Shared prefix

`bench_prefix.py` starts a fresh stock server for each condition with four slots, a 4,096 token context, a 64 MiB prompt cache and unified KV. It warms up with an unrelated question and rotates mode order each round. Four different questions share an English document. The default output cap is 16 tokens per answer.

`elapsed_ms` measures arrival to completion of the entire batch. First delta timing also starts at batch arrival and includes coordination. Each of the last three requests needs at least 300 cached tokens to count as a document hit. A 24 token template hit is counted separately. The fixed 128 token diagnostic uses `--ignore-eos` only in the isolated synthetic server. Normal clients retain normal stopping rules.

### Native lookup

`bench_native.py` rotates five conditions using the same patched binary. They are plain decoding, default ngram-simple, native N=8 with caps of 15 and 63, and DraftSpan with cap 63. Each group restarts and warms up with prefix reuse disabled. Generation is greedy with one sequence and two CPU threads.

`wall_ms` covers the local request including prefill. The backend reports `predicted_ms` and `draft_n_accepted`. Run the trace separately to check summed draft lengths against logs. Trace times are excluded from the results.

| Input | Task |
| --- | --- |
| `copy` | Copy 106 numbers |
| `copy_long` | Copy 160 numbers. The model did not follow the longer source, so we kept this case and added an explicit continuation |
| `prefix` | Continue the original sequence from an opening of eight numbers |
| `edit` | Replace two numbers with markers |
| `gap` | Continue from a numeric prefix when the source contains two markers |
| `open` | Answer an open science question |

These are development examples. `same_stream` compares the generated stream with the first plain run for that input to flag changes in work volume. Repetitions show scheduling noise. They cannot establish document quality or significance across inputs.

### Python binding

`bench_draft.py` loads, warms and resets each condition independently with a 768 token context, batch size 128 and two threads. It rotates plain decoding, all logits alone, default lookup, native 8/15 and DraftSpan caps of 15 and 63.

`wall_ms` includes proposer setup, prefill and generation, excluding model loading and tokenization. `accepted_observed` counts only acceptances confirmed at the next callback. The last round is never inferred. `histogram` counts actual draft proposals.

## Diagnostics and summaries

`exercise_native.py` forces two marker insertions with the existing grammar to check nearby recovery. It also runs four concurrent requests with a budget of 32 positions. Each log entry describes a proposal, so several can belong to one round. Only counts survive the temporary logs. Use synthetic data for debug logging. These checks are excluded from timing tables.

Run `python checks/summarize.py` to summarize the bundled evidence as JSON. For your own run, put the corresponding files in a separate directory as `native.jsonl`, `cpu.jsonl`, `prefix4.jsonl`, `prefix40.jsonl`, `prefix128.jsonl` and `fixed128.jsonl`. Pass that directory as the script's positional argument.

## Transformers adapter

The GPT-NeoX check uses [EleutherAI Pythia 14M](https://huggingface.co/EleutherAI/pythia-14m/tree/cf967c0a9a04383db6f7b1108d86b2962634b4ac). Our isolated environment used Python 3.11, PyTorch 2.0.0+cpu, NumPy 1.26.4, Transformers 4.46.3, tokenizers 0.20.3, safetensors 0.6.2, huggingface-hub 0.26.2 and fsspec 2024.10.0. Use a separate environment for this version specific internal API. The loader uses verified local safetensors with remote code disabled.

```sh
python -B checks/fetch_pythia.py
python -B checks/check_transformers.py --out hf-new.jsonl
```

The first script downloads and verifies six files at a pinned revision. The second runs offline. For each input it runs plain generation, built-in lookup, the custom proposer and plain generation again, with a 64 token budget per run. Records contain model revision, counts and stream comparisons.

## Before integration

Compare plain decoding and the best native lookup on the target model, quantization, template, concurrency and input lengths. Check actual output volume, accepted tokens, windows, failures, cancellations, batch time and tail latency to the first delta. Test shared material first and then concurrent unrelated inputs. Keep the ordinary path for analysis that rarely copies source text.
