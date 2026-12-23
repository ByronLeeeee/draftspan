# DraftSpan A100 policy experiments

The two builds are research overlays on the DraftSpan patch shipped at e429acc. The original patch is unchanged. Every test uses a synthetic prompt and one model. No public service is required.

1. On the **Linux build host**, provide an existing llama.cpp checkout containing 5c9cd370bbf6c9fa4aaf4a73fd28c89df47d6098 and a fresh output path. Use LF checkouts. Run `bash experiments/a100/build.sh /path/to/llama.cpp /path/to/new-out`. The command extracts independent source trees, applies the existing patch and each overlay, runs CPU smoke tests and builds two SM80 servers. This convenience script reconstructs a clean build. The measured servers used the FWQ incremental CUDA 12.6 / GCC 11 build tree.
2. On **Colab A100**, run `policy.ipynb`. Verify hardware first. Upload lab.gz and general.gz to /content. The notebook embeds the exact Python runners and checks the uncompressed server hashes. For independently built servers, verify hashes against your build host and replace the expected values before running. Use a clean runtime for each new experiment. Keep the same VM for both phases. There is no compilation in the notebook.
3. Save policy2.zip and the final general.zip after idle.py finishes. Run `python experiments/a100/report.py policy2.zip` and `python experiments/a100/report.py general.zip`. Each writes a neighboring CSV. Timed trials use greedy decoding, disabled prompt reuse, one warmup per server and reversed order on the repeated subset. Single-client throughput divides summed generated tokens by summed decode seconds. Multi-client throughput divides summed tokens by elapsed batch seconds including prefill. The matched reference deltas use only corresponding trials. One-off screening results are exploratory.
4. Inspect batches.jsonl for per-request output length, hash, draft counts and elapsed time. Check servers.jsonl for failures and layer placement. Trace runs use separate servers and are excluded from the timings. Missing trials are not counted as zero. The first matrix uses a narrow substitution grammar that recognizes the benchmark day-count list. The general build removes this literal and supports quoted article numbers and arbitrary quoted pairs. Its additional tasks include wording outside the grammar.

| Mode | Change |
| --- | --- |
| stock63 | Native ngram-simple 8/63 path in the same server, lookup extension disabled |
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
