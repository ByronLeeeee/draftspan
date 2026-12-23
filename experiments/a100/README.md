# DraftSpan A100 policy experiments

[中文](README_ZH.md) · [Results](RESULTS.md) · [Raw records](data/)

The two builds are research overlays on the DraftSpan patch shipped at e429acc. The original patch is unchanged. Every test uses a synthetic prompt and one model. No public service is required.

1. On the **Linux build host**, provide an existing llama.cpp checkout containing 5c9cd370bbf6c9fa4aaf4a73fd28c89df47d6098 and a fresh output path. Use LF checkouts. Run `bash experiments/a100/build.sh /path/to/llama.cpp /path/to/new-out`. The command extracts independent source trees, applies the existing patch and each overlay, runs CPU smoke tests and builds two SM80 servers. This convenience script reconstructs a clean build. The measured servers used the incremental CUDA 12.6 / GCC 11 build tree.
2. Open [the paired notebook](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/experiments/a100/policy.ipynb) on a fresh Colab A100. Use general.gz from step 1. Set SERVER_SHA to the digest of your uncompressed server from the trusted build host. The notebook checks the GPU, scripts, binary and model files. It downloads pinned synthetic workloads and writes the paired runner. It never builds a server.
3. Save paired.zip. Run `python experiments/a100/report.py paired.zip` or use `python experiments/a100/report.py experiments/a100/data/paired` on the published data. The CSV is written beside the input. Use stockmtp_gain_pct and fastmtp_gain_pct for comparisons with MTP enabled. Compare direct with fast and stock63 when MTP is off.
4. Each configuration warms up separately. Single-request rates use summed tokens divided by summed decode time. Concurrent rates use all generated tokens divided by summed batch wall time including prefill. The second trial reverses the mode and task order. Greedy decoding and disabled prompt reuse apply to all modes. Check output tokens, matching hashes and total times together.

## Earlier screening runs

The data directories policy2 and general hold the original JSON and JSONL files. The same report command accepts either directory. To reproduce the initial screen, prepare lab.gz as llama-server at the path specified by bench.py. Run `python bench.py single multi long long:1 multi:1 single:1 probe` from the experiment directory on Colab after downloading the model. The follow-up uses general.gz as llama-general under the same root. Run `python extra.py single single:1`, then `python follow.py`, then `python idle.py`. For independent builds, replace the executable hash in these legacy scripts with the digest from your build host. Use a fresh output directory when settings change.

Inspect batches.jsonl for per-request output length, hash, draft counts and elapsed time. Check servers.jsonl for failures and layer placement. Trace runs use separate servers and are excluded from the timings. Missing trials are not counted as zero. The first matrix uses a narrow substitution grammar that recognizes the benchmark day-count list. The general build removes this literal and supports quoted article numbers and arbitrary quoted pairs. Its additional tasks include wording outside the grammar.

| Mode | Change |
| --- | --- |
| stock63 | Native ngram-simple 8/63 path in the same server, lookup extension disabled |
| stockmtp / fastmtp | Native 8/63 or Fast with the same two-token MTP fallback as mixmtp |
| fast | Current DraftSpan, 256 positions with fast entry |
| tail | Allow any draft width from 2 through 63 |
| hybrid | Native lookup first, switch to DraftSpan for recovery after rejection |
| edit | Search an edited copy of the source when the instruction matches. Verify against the unchanged model input |
| cost | Use measured draft-to-accept wall time within a request to choose 7, 31 or 63 after early rejections |
| sleep | Temporarily skip searches after repeated misses |
| multi | Allow matching continuations shared by competing positions in the prompt |
| share | Divide available positions across real proposals, reserving a row per sequence |
| combo | Hybrid, tail, share and edit |
| direct | Tail, share and edit |
| assist | Edit and share in the general trial. Share is inert with one client |
| mtp / mixmtp | Request native two-token MTP alone or together with the direct settings. Inspect actual support before interpreting results |
| idle | Direct plus backoff on concurrent trials |
| both | General combo with the two-token MTP fallback |

The candidate lookup never commits an edit on its own. A shorter completion, a changed token stream or a high acceptance rate alone does not establish faster completion of equivalent work. The long legal prompts request the first 36 clauses, not a complete 64K output. The input token count for the numeric copy task differs from the output budget. The shared slot limit applies to the experimental lookup, not to the native comparator. All results describe this llama.cpp setup only.
