# 复测步骤

[English](REPRODUCE.md) · [项目首页](README_ZH.md)

<a id="regular-edits-v5"></a>

## 规律修改策略（第五版）

用 Python 3.10 或更新版本运行[合成负载生成器](examples/regular_workloads.py)。每行 JSONL 是一批兼容 OpenAI Chat 的请求体。同一批并发发送，全部完成后再发下一批。排除两次预热，按 A、B、B、A 顺序运行，关闭前缀复用。参见[统计口径](RESULTS_ZH.md#regular-edits-v5)和[汇总 CSV](evidence/rtx6000d-v5.csv)。精确回放引擎还需要私有 NInfer 构建和日志。

```sh
python examples/regular_workloads.py > workloads.jsonl
cmake -S tests -B build/native -DCMAKE_BUILD_TYPE=Debug
cmake --build build/native --config Debug
ctest --test-dir build/native -C Debug --output-on-failure
```

[C++17 头文件](include/regular_edits.hpp)可独立接入。源码和执行字符集使用 UTF-8。调用示例见[原生测试](tests/regular_edits.cpp)。

1. 每个文本请求新建一个 `l1_portable::RegularEdits`，传入最近一轮用户消息前 768 个 token 解码后的文本，包含 `user\n` 前缀。释放、取消或上下文移动后丢弃。首行需命中支持的中文批量范围和修改动作。分类器最多检查 16 行正文，取带换行结尾且长度至少 24 字节的行，要求至少六行相似且占样本三分之二以上。其他语言、文末指令或不规则排版可能漏检。
2. 单路复制验证完成后调用 `observe(pos, k, used, elapsed_us)`，传入本轮开始前的输出长度、草稿长度、接受的草稿数及提议开始到提交回调的主机耗时。根据连续两次相近的拒绝间距预测下一处边界，无需额外 GPU 同步。
3. 稳定复制后调用 `choose(count, maximum)`，从 7、15、31、63 中按已有计时选窗。调用方核对计算图和位置预算，选中宽度不可用时沿用原提议。
4. 复制中断后调用 `recover(source, output, miss, center, grant, fallback)`，依次传入原文与输出 token 数组、最近失配时的输出位置、预计原文游标、允许的草稿数及常规后缀命中长度。在 96 或 1,536 个 token 半径内找到唯一匹配时可恢复复制。`generate` 交给普通生成或 MTP，`normal` 沿用后端策略。每轮只验证一条路径，按实际接受长度提交状态。混批沿用原策略。

## DraftSpan Edit 实验

在 Colab A100 上，同开双 token MTP，三项明确替换的解码速度为原生 8/63 的 **3.28 倍**（419.5 对 127.8 tok/s）。六组两轮均生成同一串 966 个 token。自由措辞和纯复制没有同样收益。实验代码单独提供，稳定补丁保持原有行为。

[六组配对结果](experiments/a100/RESULTS_ZH.md) · [复现与构建](experiments/a100/README_ZH.md) · [Colab](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/experiments/a100/policy.ipynb)

本页复测公开的可移植版。RTX 6000D 上的 NInfer 原型另有[测量说明](RESULTS_ZH.md#rtx-6000d)和[汇总数据](evidence/rtx6000d.csv)。

原始 CPU 数据请用 [fe8156f78 补丁](patches/llama.cpp-fe8156f78-l1.patch)复测。新版接入请用 [v1.2.0 补丁](patches/llama.cpp-7b923e60-l1.patch)。

## 新版兼容性检查

[上游兼容性 CI](https://github.com/ByronLeeeee/draftspan/actions/runs/51223151700) 在 Linux 上将新版补丁应用到 v1.2.0 原始源码，编译 `llama-server` 并检查 `--spec-l1-positions`。主线和旧版的 CI 任务检查应用、反向应用与头文件一致性。修改补丁、头文件或该工作流时自动运行，也可手动触发。

另在 Windows CPU 上用 [b580dc11](https://github.com/ggml-org/llama.cpp/commit/b580dc116e822c85138c7dfcfc396ec60645cb23) 和下文的 SmolLM2 模型运行集成检查。普通解码、原生 8/63 和 DraftSpan 在续写、开放问答、数字复制和带标记续写四个用例上的输出流逐组一致。运行 `python checks/exercise_native.py --server /path/to/llama-server --out exercise-master.json` 可复测两项诊断。本次强制插入两处后附近恢复两次，四路混批占用峰值为 32 个位置，预算为 32。

本机 CMake 4.3 采用 `-DCMAKE_UNITY_BUILD_RELOCATABLE=ON` 处理中文路径。MSVC 19.35 在上游 `common/peg-parser.h` 触发 C1001，测试副本将 `through(content, { { delimiter } })` 改写为 `through(content, std::initializer_list<common_peg_until_branch>{common_peg_until_branch{delimiter}})`。这处本地编译器兼容改动不在补丁内。以下计时复现步骤沿用旧版本。

## 文件与环境

1. 克隆仓库或解压源代码包后，在根目录运行命令。Windows 推荐 Python 3.11，基准脚本用到 hashlib.file_digest。客户端和策略核心可用 Python 3.10 及以上。用 `python -B -m unittest discover -s tests -v` 运行单元和本机回环测试。没有 NumPy 时会跳过可选回调测试。
2. 先阅读 [SmolLM2 135M Instruct GGUF 的说明](https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/blob/main/SmolLM2-135M-Instruct-Q8_0.gguf)。`python checks/fetch_model.py` 只向公开的 Hugging Face 地址请求一个 144,811,360 字节的模型文件，完成前核对 SHA-256。也可将同名已校验文件放在 checks/。其余基准离线运行。
3. 保留独立、干净的 [llama.cpp fe8156f78](https://github.com/ggml-org/llama.cpp/tree/fe8156f789011f6ea0baf6917ea09f88b89d9554) 和一份打补丁的构建目录。请在这个提交上应用旧补丁。请勿直接在现有服务目录内测试。上游提交全长为 `fe8156f789011f6ea0baf6917ea09f88b89d9554`。

本次补丁版使用下列 CMake 选项。Linux 可换本机生成器并指定 `-DCMAKE_BUILD_TYPE=Release`。GCC、Linux、CUDA 和其他芯片的表现要另测。

```powershell
cmake -S checks/upstream -B checks/build -G "Visual Studio 17 2022" -A x64 -DBUILD_SHARED_LIBS=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_UI=OFF -DLLAMA_OPENSSL=OFF -DGGML_NATIVE=OFF -DGGML_CUDA=OFF -DGGML_OPENMP=OFF -DGGML_BLAS=OFF -DGGML_CCACHE=OFF -DLLAMA_BUILD_NUMBER=10509 -DLLAMA_BUILD_COMMIT=fe8156f78
cmake --build checks/build --config Release --target llama-server --parallel 1
```

## 运行基准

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

脚本以独占新文件方式写入，每次复测换文件名。前七条在回环地址上创建临时进程，只传入合成材料，结束时关闭自己创建的服务。最后一条依赖已安装的 llama-cpp-python 0.3.16 和 NumPy。不同基准请顺序运行，以免竞争 CPU。部署环境的请求、证据和输出不进入这些脚本。

| 基准 | 控制变量 | 观测重点 |
| --- | --- | --- |
| bench_prefix.py | 每个条件新启同一个未打补丁的服务，固定 4 路、4096 上下文、64 MiB prompt cache、统一 KV，先用无关短问题预热。每轮旋转模式顺序。共用一份英文材料，4 个不同问题，每条输出上限 16 | `elapsed_ms` 从批次到达到全部结束，含放行等待。首字同样从批次开始计。后 3 条中至少缓存 300 个 token 才算复用了长材料。24 token 的模板命中单列 |
| bench_native.py | 同一个补丁版服务，依次对照无草稿、原生默认 ngram-simple、固定 N=8 的上限 15 和 63、移植版上限 63。每轮旋转顺序，各组重启预热，关闭请求前缀复用。单序列，目标为贪心，CPU 两线程 | `wall_ms` 是本机接口整轮时间，含预填充。`predicted_ms` 由后端报告。`draft_n_accepted` 是后端接受量。trace 单独运行并校验日志中所有窗口长度之和，耗时不计入性能表 |
| bench_draft.py | Python 绑定每组独立加载、预热并重置。768 上下文、128 处理批长、两线程。原生、只开全部 logits、内置默认、内置 8/15、移植上限 15 和 63。每轮旋转顺序 | `wall_ms` 从进入本地生成及准备提议器开始，含预填充，排除模型加载和分词。`accepted_observed` 只累计下次回调已确认的接受量，不推断末轮。`histogram` 代表真正提出的草稿数 |

原生测试中的 copy 是 106 个数字照抄，copy_long 是 160 个数字。prefix 是原始数列后给出 8 个数字的续写开头。最初扩大材料后模型没有沿用原文，故保留该用例并增加有明确续写开头的用例。这些是开发样本。edit 是把两个数改成指定标记的提示，能否沿用原文取决于模型实际输出。gap 是源序列中间有标记、要求模型接着数字前缀续写的输入。open 是一个开放科普问题。它们只覆盖几个可复现实例。`same_stream` 比较的是这个用例与首次普通解码的生成流，仅供检测不同工作量。重复运行同一输入能观察调度噪声，无法据此判断文书质量或跨输入的显著性。

固定 128 的附加条件通过服务端 --ignore-eos 强制等量。它仅用于离线合成诊断。普通客户端使用服务的正常结束规则。

## 单项诊断

exercise_native.py 另跑两个诊断。第一项用框架原有语法约束强制插入两处标记，只查附近恢复是否实际发生。第二项同时提交四份任务，用 32 个位置预算检验并发上限。每行日志代表一次提议，同轮有多行时会出现多条。日志临时存放，结束后只保留数量。不要对私有数据开启底层调试日志。这些诊断不进入速度表。

执行 `python checks/summarize.py` 可从仓库的 evidence 目录生成统计 JSON。自测文件按 native.jsonl、cpu.jsonl、prefix4.jsonl、prefix40.jsonl、prefix128.jsonl、fixed128.jsonl 命名后，把目录作为附加参数传入同一脚本。

## Transformers 适配器

另用 [EleutherAI Pythia 14M](https://huggingface.co/EleutherAI/pythia-14m/tree/cf967c0a9a04383db6f7b1108d86b2962634b4ac) 做功能检查，架构为 GPT-NeoX。本机隔离环境使用 Python 3.11、PyTorch 2.0.0+cpu、NumPy 1.26.4、Transformers 4.46.3、tokenizers 0.20.3、safetensors 0.6.2、huggingface-hub 0.26.2、fsspec 2024.10.0。建议使用单独的试验环境。旧版内部入口仅用于复现实验。加载器只使用已校验的本地 safetensors，未启用远程代码。

```sh
python -B checks/fetch_pythia.py
python -B checks/check_transformers.py --out hf-new.jsonl
```

这两个脚本按固定提交下载并校验 6 个文件，然后离线运行。每个输入依次运行普通生成、框架内置查找、自定义提议器和再次普通生成。各次 64 个 token 预算。结果只记录模型版本、数量和输出流是否一致。

## 实际接入前

在目标模型、量化、模板、并发和输入长度下，保留原始普通步与后端最佳内置 Lookup 做对照。核对真实输出量、接受数、窗口、失败与取消、整批时间及首字尾延迟。先测试同任务同材料，再测不同材料并发。普通分析如无可观的原文沿用，优先保留原来的请求路径。
