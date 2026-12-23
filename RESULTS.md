# Benchmark results

[简体中文](RESULTS_ZH.md) · [Overview](README.md) · [Reproduction guide](REPRODUCE.md)

## DraftSpan Edit experiment

On a Colab A100, Edit reached **3.28× native 8/63 throughput** on three explicit substitutions with two-token MTP enabled in both modes (419.5 vs 127.8 tok/s). All six configurations generated the same 966 tokens on both passes. Free-form edits and copying did not show the same benefit. The experimental overlay is separate from the stable patch.

[Six-way results](experiments/a100/RESULTS.md) · [Build and reproduce](experiments/a100/README.md) · [Colab](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/experiments/a100/policy.ipynb)

## RTX 6000D

Long runs of copied text benefited from wider drafts. When several questions shared one document, reusing the prefill reduced waiting time. These measurements cover the NInfer prototype. The [portable implementation](#portable-cpu-results) was tested separately on a CPU.

### Configuration

Both builds ran Qwen4-35B-A3B on one NVIDIA RTX 6000D under Linux with CUDA Graph, NVFP4 KV, GPU resident experts, a host NF4 PLE table and 4,096 tokens per prefill chunk. We kept the weights, tokenizer and quantization fixed.

The baseline already used L1 lookup, nearby matching and MTP. It allowed up to 31 draft tokens for a single copy and 15 under concurrency. The optimized build considered a wider window after at least 192 generated tokens and five consecutive aligned rounds, with at least 80 source tokens left. The graph budget was 256 verification positions. Up to four physical rows could each take 63 drafts plus an anchor. Five to eight rows could each take 31 plus an anchor. The number of active clients can differ from the physical row count.

The optimized build also prepared MTP metadata only for feasible steps and alternated document and chat work under document heavy load. For questions about one document, it marked the shared boundary and released the remaining requests after the first useful stream delta. Check cache visibility and supported graph shapes before porting these settings.

### Decode rate and throughput

| Workload | Pairs used / total | Baseline tok/s | Optimized tok/s | Change | Paired 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Copy, both hit the cap | 5/11 | 3,109 | 4,693 | +51.0% | +49.8% to +52.1% |
| Two insertions | 54/54 | 2,633 | 3,323 | +26.2% | +20.5% to +30.8% |
| 2 copies | 6/6 | 2,917 | 6,083 | +108.5% | +107.4% to +109.6% |
| 4 copies | 6/6 | 4,521 | 8,153 | +80.3% | +70.9% to +85.8% |
| 4 edits | 8/8 | 3,701 | 5,162 | +39.5% | +36.7% to +42.6% |
| 8 edits | 8/8 | 3,769 | 5,038 | +33.7% | +32.5% to +35.2% |
| 4 edits and 4 questions | 8/8 | 1,787 | 2,188 | +22.4% | +16.3% to +28.6% |
| General chat | 112/112 | 374 | 371 | −1.0% | −2.17% to +0.004% |
| Open analysis | 24/24 | 362 | 357 | −1.4% | −2.86% to −0.03% |

Of 11 pairs with explicit caps, both builds reached 4,096 tokens twice and 8,192 three times, for 32,768 tokens per build. No pair reached 12,288 tokens on both sides. At least one run stopped early in each of the six excluded pairs. In a separate set of 18 ordinary copy pairs, 13 reached at least 90% of the nominal length on both sides. Their median paired speedup was **52.5%**. All 54 edit pairs had equal output lengths, totaling 78,702 tokens per build. Matching lengths controls for work volume only.

**Window ablation.** With the same executable and CUDA libraries, raising the draft cap from 31 to 63 increased decode rate from 3,102 to 4,562 tok/s (**+47.1%**). This separate test covered three copies of about 4K tokens each, totaling 11,979 tokens per build. The gain overlaps with the combined changes above.

### Eight questions about one 32K input

Each round covered four paired batches of eight distinct questions about the same material, with 128 output tokens per answer. Both mean batch completion time and mean time to the first useful delta include waiting for the lead request.

| Metric | Baseline | Optimized | Change |
| --- | ---: | ---: | ---: |
| Initial batch | 5.641 s | 1.715 s | −69.6% |
| Initial first delta | 4.462 s | 1.084 s | −75.7% |
| Follow-up batch | 2.273 s | 0.866 s | −61.9% |
| Follow-up first delta | 1.266 s | 0.206 s | −83.7% |

The first round could already hit the cache. The reported hit rate rose from 31.3% to 87.4%. Each question still generated its own answer. For unrelated inputs from different users, refer to the concurrency results above.

### Measurement and scope

Two runs reversed build order. After warmup each build served 1,267 synthetic requests in 463 paired batches. We paired inputs, arrival intervals and output caps. The tables show selected workloads. Single request decode rate divides total output tokens minus one per request by total backend decode seconds. Concurrent throughput divides all output tokens by summed batch wall time, including queueing and prefill. The first useful delta contains nonempty text or reasoning. Paired intervals use 4,000 bootstrap resamples grouped by task ID and describe variability within this sample.

Peak sampled GPU memory rose from 60,320 to 60,788 MiB (+468 MiB). The tests measured speed and resource use only.

The [aggregate CSV](evidence/rtx6000d.csv) gives selected and total pairs, requests per build, measurements and output volumes. Change equals the optimized value divided by baseline minus one, before rounding. Higher rates and lower times are better. Timing rows omit confidence intervals. Several rows cover the same requests. The repository includes aggregate NInfer results only. The engine build and individual request logs remain private.

## Portable CPU results

**Try tuned native ngram-simple first on this workload.** On the continuation test DraftSpan took 41.3% less time than ordinary decoding and 12.8% more than native lookup at N=8 and K=63. Serial scheduling helped with short answers about one shared input. Cache visibility depends on the backend.

We ran synthetic inputs on Windows x64 with two CPU threads and [SmolLM2 135M Instruct Q8_0](https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/blob/main/SmolLM2-135M-Instruct-Q8_0.gguf). Repeating a few examples measures run variability. Results may differ on longer documents, other models, GPUs or busy services.

### Native llama.cpp

One patched Release binary (10509, fe8156f78) served single requests with prefix reuse disabled. We rotated five conditions over five repetitions per input, for 150 generations. Times are median wall seconds including prefill. Default lookup used 12/48. Tuned lookup used N=8 and caps of 15 or 63. DraftSpan started with eight matching IDs and increased its window based on confirmed progress.

| Input | Output tokens | Plain | Default | Native 8/15 | Native 8/63 | DraftSpan 8/63 | Accepted by target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Copy 106 numbers | 320 | 4.942 | 2.623 | 3.008 | 2.571 | 2.900 | 294 |
| Copy 160 numbers | 312 | 5.424 | 5.535 | 5.409 | 5.347 | 5.471 | 0 |
| Continue from supplied opening | 320 | 4.963 | 2.972 | 3.070 | 2.531 | 2.768 | 300 |
| Edit two positions | 192 | 2.987 | 2.957 | 2.957 | 2.894 | 2.913 | 0 |
| Continue past two markers | 192 | 2.878 | 1.736 | 1.797 | 1.619 | 1.818 | 174 |
| Open question | 96 | 0.880 | 0.860 | 0.836 | 0.828 | 0.861 | 0 |

Every stream matched its first plain run. An instruction to copy or edit can produce no actual copying. Zero acceptances offer no evidence of a lookup gain. Native 8/63 can start with long drafts immediately. DraftSpan starts small, which can add rounds for straightforward copies at low concurrency. See [all 150 runs](evidence/native.jsonl) and the [window trace](evidence/trace.json).

Natural inputs triggered no nearby recovery. A separate grammar forced two marker insertions and produced two nearby matches. This checks reachability only. A four row diagnostic used 32 positions with K=7 plus one anchor per row. See [diagnostics](evidence/exercise.json).

### Shared prefix scheduling

Stock llama-server 10509 used four slots, unified KV and a 64 MiB prompt cache. Each condition restarted the instance and warmed it with an unrelated prompt. Four rounds each asked four questions with 393 input and 16 output tokens per question. Both times include coordination. A long prefix hit required at least 300 reused tokens on a subsequent question. Reusing 24 template tokens did not qualify.

| Mode | Median batch seconds | Median first delta seconds | Subsequent prefix hits |
| --- | ---: | ---: | ---: |
| Direct | 3.204 | 2.643 | 0/12 |
| After first delta | 3.656 | 2.770 | 0/12 |
| After completion | 3.050 | 2.536 | 4/12 |
| Serial | 1.808 | 1.295 | 12/12 |

Serial reduced batch time by 43.6% versus direct concurrency. Each later question reused 379 tokens. Waiting for the first delta did not make the material available to other slots. See [cache records](evidence/prefix4.jsonl).

**At 128 fixed output tokens per answer the result reversed.** Serial still hit 12/12 times but took 6.244 s versus 5.736 s (+8.9%). Median first delta rose from 1.228 to 2.577 s. This isolated synthetic run ignored EOS to generate 2,048 tokens per condition. See [fixed lengths](evidence/fixed128.jsonl).

With natural stopping at a [40 token cap](evidence/prefix40.jsonl), direct and serial took 2.534 and 2.351 s, totaling 634 and 640 output tokens. At a [128 token cap](evidence/prefix128.jsonl), times were 6.483 and 5.648 s with 1,708 and 1,712 tokens. Direct batches ranged from 384 to 512 tokens while serial batches each produced 428. Work volume and host load varied. Test longer answers independently. A [separate CLI probe](evidence/probe.json) checked all four modes and metrics only output.

### Python binding

llama-cpp-python 0.3.16 ran six rounds across six conditions and three inputs (108 generations). Compare median wall seconds within this table only. The server used a different build and timing boundary.

| Input | Plain | All logits only | Default | Native 8/15 | DraftSpan cap 15 | DraftSpan cap 63 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Copy, 240 tokens | 4.978 | 5.445 | 5.691 | 3.996 | 4.045 | 3.989 |
| Two edits, 192 tokens | 4.347 | 4.831 | 12.365 | 16.080 | 4.801 | 4.818 |
| Open question, 96 tokens | 1.241 | 1.279 | 3.373 | 4.202 | 1.274 | 1.317 |

The largest actual draft with cap 63 was 31. After token 192, a 240 token budget leaves fewer than 63 positions. Copy performance was close to native 8/15. DraftSpan proposed no drafts for editing or open questions but still incurred logits and callback costs. Both native lookup configurations changed the open answer stream relative to the initial plain run, so that row also reflects output differences. See [binding records](evidence/cpu.jsonl).

### Transformers 4.46.3

[Pythia 14M](https://huggingface.co/EleutherAI/pythia-14m) uses GPT-NeoX. Each of four synthetic inputs generated 64 tokens. A repeated English sentence produced 43 proposed and accepted tokens. Number continuation, repeated words and an open question produced no proposals. The custom callback and subsequent plain run matched the initial plain stream on all four inputs. Built-in lookup differed on one numeric sequence. This was an interface and scope check without timing. See [records](evidence/hf.jsonl).
