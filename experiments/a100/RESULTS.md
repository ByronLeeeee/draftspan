# DraftSpan Edit on a Colab A100

[简体中文](RESULTS_ZH.md) · [Reproduce](README.md) · [Paired records](data/paired/)

**Explicit substitutions benefited with and without MTP.** The three-edit task produced identical 966-token sequences across six modes and two passes. With two-token MTP, Edit reached 419.5 tok/s versus 127.8 for native 8/63 and 120.3 for Fast. Without MTP the rates were 349.9, 126.3 and 88.3 respectively. The open question gained mainly from MTP. Free wording outside the rule grammar lost speed. Eight simultaneous edits ran fastest with Edit alone.

## Throughput in tokens per second

Single requests divide total output by decode time. Eight-client rows divide total output by batch wall time including prefill. Both percentage columns compare Edit + MTP with the indicated MTP-enabled baseline. ¹ Matches count identical token-ID sequence hashes for Edit + MTP versus Native + MTP. Identical outputs do not establish document quality.

| Workload | Native | Native + MTP | Fast | Fast + MTP | Edit | Edit + MTP | vs native + MTP | vs Fast + MTP | Output matches¹ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Contract edit | 131.5 | 220.7 | 149.4 | 255.7 | 278.5 | 330.5 | +49.7% | +29.3% | 2/2 |
| City | 178.3 | 192.4 | 174.6 | 189.4 | 348.8 | 483.8 | +151.5% | +155.5% | 2/2 |
| Amount | 142.6 | 206.7 | 171.0 | 240.2 | 257.3 | 502.6 | +143.1% | +109.2% | 2/2 |
| Three edits | 126.3 | 127.8 | 88.3 | 120.3 | 349.9 | 419.5 | +228.3% | +248.8% | 2/2 |
| Free wording | 121.4 | 117.2 | 109.3 | 109.7 | 110.0 | 107.9 | -7.9% | -1.6% | 2/2 |
| 16 of 32 clauses | 178.0 | 184.3 | 175.7 | 195.1 | 367.9 | 475.0 | +157.7% | +143.5% | 2/2 |
| Open question | 104.1 | 142.5 | 104.9 | 146.0 | 104.7 | 144.3 | +1.2% | -1.2% | 2/2 |
| High overlap | 636.2 | 598.3 | 541.3 | 506.8 | 583.8 | 558.3 | -6.7% | +10.2% | 2/2 |
| 8 copies | 471.4 | 435.2 | 428.8 | 401.4 | 440.4 | 428.5 | -1.5% | +6.7% | 16/16 |
| 8 edits | 352.8 | 285.4 | 368.0 | 345.5 | 441.1 | 424.5 | +48.7% | +22.9% | 9/16 |
| 4 edits + 4 questions | 246.3 | 208.7 | 215.1 | 252.0 | 264.6 | 269.1 | +29.0% | +6.8% | 4/16 |
| 8 questions | 304.2 | 291.7 | 294.9 | 270.1 | 291.7 | 280.0 | -4.0% | +3.7% | 0/16 |
| 1 copy + 7 questions | 241.6 | 306.6 | 232.7 | 231.6 | 313.1 | 289.5 | -5.6% | +25.0% | 2/16 |
| 32K copy, 8192 out | 656.4 | 636.2 | 645.3 | 627.9 | 650.4 | 630.1 | -1.0% | +0.4% | 2/2 |
| 32K contract | 268.4 | 308.9 | 310.8 | 327.9 | 421.8 | 452.3 | +46.4% | +37.9% | 2/2 |
| 64K contract | 260.1 | 319.2 | 303.4 | 345.9 | 412.1 | 500.3 | +56.7% | +44.6% | 2/2 |

## Mean elapsed seconds per request or concurrent batch

| Workload | Native | Native + MTP | Fast | Fast + MTP | Edit | Edit + MTP |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Contract edit | 6.21 | 3.86 | 5.50 | 3.38 | 3.12 | 2.70 |
| City | 5.79 | 5.02 | 5.91 | 5.10 | 3.14 | 2.22 |
| Amount | 8.65 | 4.68 | 7.20 | 4.07 | 4.90 | 2.14 |
| Three edits | 8.02 | 7.94 | 11.31 | 8.41 | 3.13 | 2.68 |
| Free wording | 7.39 | 7.62 | 8.17 | 8.12 | 8.12 | 8.25 |
| 16 of 32 clauses | 7.16 | 6.44 | 7.25 | 6.11 | 3.69 | 2.78 |
| Open question | 1.32 | 1.00 | 1.31 | 0.98 | 1.31 | 0.99 |
| High overlap | 1.38 | 1.44 | 1.51 | 1.59 | 1.45 | 1.51 |
| 8 copies | 13.03 | 14.12 | 14.33 | 15.31 | 13.95 | 14.34 |
| 8 edits | 12.13 | 14.97 | 11.62 | 12.38 | 9.69 | 10.07 |
| 4 edits + 4 questions | 11.80 | 14.35 | 13.80 | 11.54 | 10.98 | 10.79 |
| 8 questions | 5.05 | 5.27 | 5.21 | 5.69 | 5.26 | 5.49 |
| 1 copy + 7 questions | 8.74 | 6.89 | 9.08 | 9.12 | 6.75 | 7.29 |
| 32K copy, 8192 out | 21.56 | 22.36 | 21.76 | 22.56 | 21.67 | 22.53 |
| 32K contract | 15.70 | 15.29 | 14.84 | 15.00 | 13.47 | 13.65 |
| 64K contract | 25.69 | 25.63 | 24.76 | 25.28 | 23.40 | 23.89 |

On the 64K contract, Edit + MTP improved decoding by about 57% over Native + MTP and cut elapsed time by about 7%. The prompt requests the first 36 clauses with six substitutions. MTP changed some outputs across settings, including 1623 tokens with MTP versus 1656 without on that task. Concurrent workloads varied across the two passes. Treat these as observations on synthetic inputs.

## Method

On 2026-12-23 we ran one high-memory Colab VM with an A100-SXM4 40GB and driver 580.82.07. The Qwen4-35B-A3B GSQ-RCO Q3_K model used a CPU-mapped Q8_0 N-gram table. All configurations used the same general build of llama.cpp 5c9cd370. Native is the ngram-simple 8/63 path with lookup extensions disabled. Fast uses the e429acc settings with 256 positions. Edit adds a rewritten lookup source, flexible tail widths and shared budgets. The same two-token draft-mtp fallback was enabled in one arm of each pair.

We checked input hashes, server arguments and MTP initialization for 36 server starts, 192 timed batches and 612 requests. Each mode had a warmup, greedy decoding, prompt reuse disabled and reversed order on the second pass. [Configuration](data/paired/config.json) and [server logs](data/paired/servers.jsonl) identify the files, model revision and hardware.

## Earlier experiments

[Screening](data/policy2/) covers 296 batches and 716 requests plus 36 separate trace records. [Generalized editing](data/general/) covers 179 batches and 599 requests. These runs used a different VM. The first screen had a fixed phrase pair for lists of numbered clauses. The general build parses arbitrary quoted pairs in supported Chinese instructions. Native-first recovery helped copying but slowed dense edits. Timing-based widths, shared continuations, sleeping and budget sharing alone gave inconsistent gains. Only the paired study above includes both native and Fast MTP controls.
