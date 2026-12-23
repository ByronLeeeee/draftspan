# DraftSpan

[English](README.md) · [更新记录](CHANGELOG_ZH.md) · [移植协议](PORTING_ZH.md) · [实测数据](RESULTS_ZH.md) · [复测步骤](REPRODUCE_ZH.md) · [MIT 许可](LICENSE) · [下载](https://github.com/ByronLeeeee/draftspan/releases)

DraftSpan 为复述、局部改写和同材料多问提供两种可独立使用的优化。

- **请求内原文查找**根据已提交的 token 定位可复制段落，遇到编辑时在附近重新匹配，再按连续接受情况和验证预算调整草稿长度。目标模型负责验证每一轮。
- **共享前缀调度**比较直接并发、首个有效增量后并发、首条结束后并发和串行四种方式。现有 Agent 可直接调用 [Python 示例](examples/agent.py)。

## DraftSpan Edit 实验

在 Colab A100 上，同开双 token MTP，三项明确替换的解码速度为原生 8/63 的 **3.28 倍**（419.5 对 127.8 tok/s）。六组两轮均生成同一串 966 个 token。自由措辞和纯复制没有同样收益。实验代码单独提供，稳定补丁保持原有行为。

[六组配对结果](experiments/a100/RESULTS_ZH.md) · [复现与构建](experiments/a100/README_ZH.md) · [Colab](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/experiments/a100/policy.ipynb)

## RTX 6000D 实测

### NInfer 规律修改策略（第五版）

单张 RTX 6000D 两次对照中，**逐条密集修改分别提速 79.7% 和 80.7%**。[C++17 策略](include/regular_edits.hpp)先识别中文批量指令和重复行结构，再根据草稿被拒的位置判断修改间距是否稳定。策略预测下一处修改，按实测验证成本调整窗口，找到唯一匹配的后缀后接回原文。

A 为已启用 Edit 和 MTP 的上一版 NInfer，B 在此基础上加入第五版策略。两版均使用 Qwen4-35B-A3B。单路统计解码速度，并发统计整批吞吐，单位均为 tok/s。

| 场景 | 首测 A → B | 变化 | 复测 A → B | 变化 |
| --- | ---: | ---: | ---: | ---: |
| 逐条密集修改 | 955.1 → 1,716.2 | +79.7% | 951.4 → 1,718.9 | +80.7% |
| 库存逐行替换 | 765.6 → 1,162.7 | +51.9% | 766.3 → 1,161.7 | +51.6% |
| 长文复述 | 4,908.6 → 4,932.7 | +0.5% | 4,901.2 → 4,930.7 | +0.6% |
| 同题重写四次 | 4,161.4 → 3,231.7 | -22.3% | 3,560.1 → 4,092.3 | +14.9% |
| 四组不同重写 | 2,471.1 → 2,503.7 | +1.3% | 2,770.7 → 2,417.4 | -12.8% |
| 八路修订 | 6,640.2 → 6,506.2 | -2.0% | 6,424.6 → 6,783.2 | +5.6% |
| 八路问答 | 1,334.9 → 1,354.2 | +1.4% | 1,308.9 → 1,336.3 | +2.1% |
| 四改四问 | 2,718.2 → 2,707.5 | -0.4% | 2,771.3 → 2,758.4 | -0.5% |

自由重写没有触发新策略，速度仍有波动，四组不同重写在复测中慢了 12.8%。两次实验都有其他任务共享主机。表中数据来自已集成的 NInfer。公开头文件供后端按需接入，现有 llama.cpp 补丁沿用原有策略。

[结果与局限](RESULTS_ZH.md#regular-edits-v5) · [接入与复测](REPRODUCE_ZH.md#regular-edits-v5) · [汇总 CSV](evidence/rtx6000d-v5.csv)

### DraftSpan Edit 与 NInfer 线上版对比

在单张 RTX 6000D 上，**同时修改地点、称谓和运费时，解码速度达到原来的 4.33 倍**。两版输出相同的 831 个 token，整次请求从 **1.048 秒缩短到 0.275 秒**。8 路同时修改的总吞吐提高了 **32.6%**。

2026 年 12 月 23 日，使用 Qwen4-35B-A3B 对比原线上版 `mix63` 和在其上增加 Edit 的版本。两版均启用 L1、动态窗口、MTP、混批和 CUDA Graph，使用 NVFP4 KV 和驻留主机内存的 NF4 查表。Edit 根据明确的替换指令生成仅供查找草稿的文档副本，目标模型仍按原始输入验证。

| 场景 | mix63（tok/s） | 加入 Edit（tok/s） | 速度变化 | 请求或整批耗时（秒） |
| --- | ---: | ---: | ---: | ---: |
| 长文复述（输出 3,351 token） | 4,620.7 | 4,710.8 | +1.9% | 0.823 → 0.809 |
| 48 条中修改 3 条 | 3,231.6 | 4,214.9 | +30.4% | 0.576 → 0.455 |
| 48 条中修改 24 条 | 2,007.0 | 3,872.0 | +92.9% | 0.890 → 0.488 |
| 同时替换地点、称谓和运费 | 826.1 | 3,579.5 | +333.3% | 1.048 → 0.275 |
| 自由措辞修改 | 838.8 | 846.9 | +1.0% | 1.038 → 1.025 |
| 普通问答 | 366.5 | 380.9 | +3.9% | 1.421 → 1.366 |
| 8 路修改 | 4,437.6 | 5,884.7 | +32.6% | 1.009 → 0.761 |
| 8 路问答 | 1,200.4 | 1,310.3 | +9.2% | 1.280 → 1.172 |
| 4 路修改加 4 路问答 | 2,032.5 | 2,091.6 | +2.9% | 1.481 → 1.439 |

[单轮实测数据](evidence/rtx6000d-edit.csv)。每版预热后各跑 30 个合成请求，直连引擎，均未命中前缀缓存。单路速度为输出 token 数减一后除以解码秒数，并发速度为总输出量除以整批耗时，含输入处理。单轮小幅差异不足以确认稳定收益。

复述和修改的输出文本一致，开放问答的文本有差异。要求改 24 条时，两版都只检测到 23 处目标地名。混跑时平均首 token 等待从 112.3 毫秒升至 124.7 毫秒。

### 早期 NInfer 原型测试

在单张 **NVIDIA RTX 6000D** 上运行 **Qwen4-35B-A3B**，长文复述的单路解码速度提高了 **51.0%**，两路并发的总吞吐提高了 **108.5%**。对同一份 32K 材料一次问八个问题，等齐全部回答的时间从 **5.64 秒缩短到 1.72 秒**。

这组数据来自 **NInfer 原型**。基线已启用请求内 Lookup、附近搜索和 MTP。优化版放宽连续命中时的验证窗口，按批次分配验证位置，并协调共享前缀请求的发送时机。表中反映整套配置的变化。本仓库提供可移植实现，公开版 llama.cpp 补丁的 CPU 实测见下一节。

| 场景 | 配对批次 | 基线 | 优化后 | 变化 |
| --- | ---: | ---: | ---: | ---: |
| 单路长文复述，等长输出 | 5/11 | 3,109 tok/s | 4,693 tok/s | **+51.0%** |
| 单路局部修改，插入两处 | 54/54 | 2,633 tok/s | 3,323 tok/s | **+26.2%** |
| 两路并发复述 | 6/6 | 2,917 tok/s | 6,083 tok/s | **+108.5%** |
| 四路并发复述 | 6/6 | 4,521 tok/s | 8,153 tok/s | **+80.3%** |
| 四路并发修改 | 8/8 | 3,701 tok/s | 5,162 tok/s | **+39.5%** |
| 八路并发修改 | 8/8 | 3,769 tok/s | 5,038 tok/s | **+33.7%** |
| 四路修改加四路问答 | 8/8 | 1,787 tok/s | 2,188 tok/s | **+22.4%** |
| 共享 32K 材料首轮八问，整批耗时 | 4/4 | 5.641 秒 | 1.715 秒 | **−69.6%** |
| 同组八问，平均首 token 等待 | 4/4 | 4.462 秒 | 1.084 秒 | **−75.7%** |

单路看解码速度，并发看含排队和预填充的总吞吐，最后两行是平均等待时间。首行仅计两版都用满相同输出预算的 5 对，每版合计 32,768 个 token。局部修改 54 对全部等长。普通单人问答和开放分析的解码速度分别下降 1.0% 和 1.4%。测试只衡量性能。

完整测试覆盖 463 个配对批次，每版 1,267 个合成请求。查看[测量方法、区间和单项对照](RESULTS_ZH.md#rtx-6000d)及[汇总 CSV](evidence/rtx6000d.csv)。

## 可移植版的 CPU 对照

下表是 SmolLM2 135M Q8_0 在 Windows CPU 上的合成样本，时间包含预填充。前两行每次输出 320 个 token，对照为同一个 llama.cpp 程序的内置默认 Lookup。

| 任务 | 对照耗时 | DraftSpan 耗时 | 耗时变化 |
| --- | ---: | ---: | ---: |
| 给出开头后续写原文 | 2.972 秒 | 2.768 秒 | −6.9% |
| 直接照抄数字清单 | 2.623 秒 | 2.900 秒 | +10.6% |
| 同材料四问，每问 16 token，直接并发与串行 | 3.204 秒 | 1.808 秒 | −43.6% |
| 同材料四问，每问固定 128 token，直接并发与串行 | 5.736 秒 | 6.244 秒 | +8.9% |

在上述两种复制任务中，调到 N=8、K 上限 63 的原生 Lookup 都更快。建议先跑后端自带的查找，再用自己的负载判断是否需要编辑恢复与批量限额。查看[全部对照及原始记录](RESULTS_ZH.md)。

## 快速开始

[在 Colab 打开 Qwen4 A100 基准](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/notebooks/draftspan_colab_qwen4_35b_a3b_ZH.ipynb)。同一个服务端程序对比普通解码、原生 8/63、DraftSpan 默认升档和快速升档（`--spec-l1-fast`）。测试覆盖 32K token 原文续写（最多输出 8K）、32 条合同的五档修改密度，以及 2、4、8 人并发。单路看解码速度，并发看整批输出量除以整批耗时。模型下载约 38.4 GB，运行会消耗 Colab 算力额度。

```sh
git clone https://github.com/ByronLeeeee/draftspan.git
cd draftspan
python -m pip install .
draftspan --help
draftspan-probe --help
```

安装包和仓库名为 `draftspan`。Python 模块沿用 `l1_portable`，旧的 `l1-batch` 命令也可使用。验证基础功能不需要下载模型。

```sh
python -B -m unittest discover -s tests -v
python checks/summarize.py
```

## 选择接入方式

| 手上有什么 | 入口 | 能改变什么 |
| --- | --- | --- |
| 兼容 OpenAI Chat Completions 的流式文本端点 | `draftspan` | 请求发出的时机，主要影响重复预填充 |
| llama.cpp 源码 | [原生补丁](patches/llama.cpp-7b923e60-l1.patch) | 服务端用原文提议草稿，沿用原生验证 |
| Hugging Face Transformers 4.46.3 | [候选适配](l1_portable/transformers.py) | 单条 CPU 文本，调用框架的 assisted generation |
| 小型 GGUF 和 llama-cpp-python | [Python 示例](examples/llama_lookup.py) | 单请求、短上下文、贪心生成 |
| 其他自研后端 | [C++ 头文件](include/l1_lookup.hpp) 或 [Python 实现](l1_portable/draft.py) | 查找、局部恢复、窗口选择。KV 和调度由后端负责 |

本包是独立实现。具体模型能否加速要用同一后端的普通解码与内置查找做对照。见 [实测](RESULTS_ZH.md) 和 [迁移协议](PORTING_ZH.md)。

## 1. 同材料多问

需要 Python 3.10 或更新版本。请先按快速开始安装命令行工具。客户端仅使用标准库。也可以从 [Releases](https://github.com/ByronLeeeee/draftspan/releases) 下载 wheel 后离线安装。下面的地址指向用户自己运行的服务。先把模型别名换成自己的。

```sh
draftspan examples/questions.json --base-url http://127.0.0.1:8080/v1 --model demo --mode direct --metrics-only
draftspan examples/questions.json --base-url http://127.0.0.1:8080/v1 --model demo --mode first --metrics-only
```

示例是虚构的短材料，只适合检查连接。测速请用较长的合成材料，确保不同轮次使用独立冷前缀或重启隔离测试实例。重复提交同一份已缓存材料会夸大后测方案的优势。

输入 JSON 只有 `material`、`questions` 和可选 `system`。同一批限一个用户、一份材料、同一模型和一组独立问题。程序依序拼接材料、两个换行和问题。它不会替用户拆分相互依赖的推理步骤。每个问题都独立生成。默认输出按原顺序包含回答，可加 `--metrics-only` 只输出计数与耗时。

| 参数 | 放行方式 |
| --- | --- |
| `--mode direct` | 默认，立即并发。服务端已经合并同批前缀时先用它 |
| `--mode first` | 第一条有非空正文或推理增量时放行。只收到了角色或 HTTP 头会继续等 |
| `--mode complete` | 第一条流结束后放行。适用于完成后才发布缓存的服务 |
| `--mode serial` | 同时只发一问。用于测试只复用空闲序列的服务 |

`first` 和 `complete` 默认等待上限为 3.5 秒，超时或首条出错都放行。`--parallel` 默认为 8，`--wait-seconds` 只控制等待首条的时间，`--timeout` 控制网络读写超时。并发模式下计时从整批到达开始，`first_ms` 包含排队，遇到思考模型按第一个有效流增量计。`cached_tokens` 为后端上报的计数，缺失是 null。`finish=length` 表示生成到上限。任何一问失败时退出码为 1，其他结果仍保留。

如果需要密钥，设置环境变量并传 `--key-env MY_KEY`，客户端只读取明确指定的变量。默认使用 HTTPS 或本机回环 HTTP。只有受信网络才考虑 `--allow-http`。程序拒绝自动重定向。端点必须是可信的，因为问题和材料会发给该端点。默认请求流式用量，后端若不支持 `stream_options` 就加 `--no-usage`。仅在目标服务已支持分界字段时使用 `--profile ninfer`。默认标准模式不带专有字段。

已有 Agent 可以直接调用 `l1_portable.batch.fanout`。让 SDK 的流式回调在真正可复用时触发 `ready()`，见 [示例](examples/agent.py)。不要把不同用户或不同材料凑到同一批。隔离后端的 KV 缓存仍然依靠服务端自身的权限和缓存策略。

### 给新端点做一次合成测试

```sh
draftspan-probe --base-url http://127.0.0.1:8080/v1 --model demo --rows 24 --rounds 1 --count 4 --max-tokens 16
```

这条命令会发 16 个独立请求，使用数字、书桌和读书任务组成的合成英文材料。每个条件使用新的材料编号，尽量消除上一批热缓存的影响。可以增加 rows 达到后端的最低缓存长度，并用真实业务常见的输出长度再测一次。默认 4 轮、4 路，共 64 个请求。收费端点会产生用量。只在自有或获准端点运行。命令只输出指标。若有失败、内容被过滤、只有推理片段、缺少用量或整批输入或输出 token 数最小值低于最大值的 95%，就将 fastest_observed 留空。单轮排名仅用于检查接入，脚本不会自动改动服务配置。

## 2. 使用独立的 llama.cpp 补丁

[新版补丁](patches/llama.cpp-7b923e60-l1.patch)适用于 v1.2.0，也已在 [master 快照](https://github.com/ggml-org/llama.cpp/commit/b580dc116e822c85138c7dfcfc396ec60645cb23)上检查。使用本页链接获取新版。DraftSpan v0.1.1 附件中的[旧补丁](patches/llama.cpp-fe8156f78-l1.patch)仅对应 `fe8156f78`，用于复现原 CPU 数据。两个补丁选一个。

新版源码包含 [Qwen4 支持](https://github.com/ggml-org/llama.cpp/pull/33626)。本项目尚未在 llama.cpp 上实测 Qwen4 的 GPU 推理。

先准备 [llama.cpp v1.2.0](https://github.com/ggml-org/llama.cpp/tree/7b923e60af99239b876f33c192b736623ab573cf) 的独立干净源码树。补丁自带头文件，打开功能只需增加一个参数。以下命令在源码树根目录执行，替换补丁和模型绝对路径。

```sh
git rev-parse HEAD
git apply --check /path/to/llama.cpp-7b923e60-l1.patch
git apply /path/to/llama.cpp-7b923e60-l1.patch
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_BUILD_UI=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF
cmake --build build --config Release --target llama-server --parallel 2
build/bin/llama-server -m /path/to/model.gguf --alias demo --host 127.0.0.1 --port 8080 -np 1 --spec-type ngram-simple --spec-ngram-simple-size-n 8 --spec-ngram-simple-size-m 15 --spec-l1-positions 16
```

Windows 的 Visual Studio 生成器一般把程序放在 `build/bin/Release/llama-server.exe`。使用静态库编译的实测参数见 [复测步骤](REPRODUCE_ZH.md)。其他提交建议人工比对接口后重新生成差异。使用标准 Git LF 行尾可避免行尾冲突。

正数 `--spec-l1-positions` 配合 `--spec-type ngram-simple` 启用移植策略。入口固定比较 8 个 token ID，附近恢复最短 4 个。`size-m` 是单条草稿的上限。程序按当前参与 L1 的序列数分摊位置预算，每行预留一个锚点。它是本提议器的额外限额，真实 KV、输出预算和批次资源仍由 llama.cpp 管理。省略新参数或设为 0 会运行原来的 ngram-simple。连同 `--spec-type` 及相关参数一起省略即可对照普通解码。清洁工作树可用 `git apply --reverse --check` 后再反向应用，重新编译还原。

## 3. Python 适配与原生接入

已安装 `llama-cpp-python==0.3.16` 和 NumPy 时，可运行以下短示例。

```sh
python examples/llama_lookup.py /path/to/model.gguf --max-k 7 --max-new 96
python -m unittest discover -s tests -v
```

示例使用模型自带的补全循环。0.3.16 中须显式传 `logits_all=True`。仅分数数组约占 `4 × n_ctx × 词表大小` 字节。词表 49,152、上下文 768 时约为 144 MiB。长上下文请优先用原生入口。示例只覆盖单请求文本贪心。没有附带模型权重。

Hugging Face 的示例通过一个 mixin 给现有模型增加 `generate_l1`，保留原来的 `generate`。它只在当前调用范围里提供候选。使用的是 [4.46.3 的候选接口](https://github.com/huggingface/transformers/blob/v4.46.3/src/transformers/generation/utils.py)。该入口属于内部 API，换版本要重新核对。当前入口限单条无填充文本、CPU、贪心、动态缓存及标准解码器。快速试用见 [Pythia 脚本](checks/check_transformers.py)。

```python
from transformers import GPTNeoXForCausalLM
from l1_portable.transformers import L1GenerationMixin

class WithLookup(L1GenerationMixin, GPTNeoXForCausalLM):
    pass

# local_path 是本地已核对的 Pythia 模型，ids 是其 tokenizer 生成的 [1, length] 张量。
model = WithLookup.from_pretrained(local_path, local_files_only=True,
                                   use_safetensors=True, attn_implementation="eager").eval()
tokens, stats = model.generate_l1(ids, max_new_tokens=64, max_k=7)
```

头文件独立于 Python。C++17 编译示例为 `c++ -std=c++17 -O2 -Iinclude tests/native.cpp -o l1-test`，然后运行 `./l1-test`。不要为测试加 `-DNDEBUG`。框架集成前确认同一请求的实际提交、取消和状态恢复方式。

## 适用范围

项目使用合成材料。仓库附带可移植版的原始计时和 NInfer 原型的汇总数据。服务端接入只在注明的构建和模型上做过验证。

遇到 `content_filter` 时，客户端保留结束原因和已经收到的正文。只有推理片段的完整流返回空正文。客户端丢弃推理内容，仍要求有效的结束原因和 `[DONE]`。

## 许可

DraftSpan 采用 [MIT 许可证](LICENSE)。补丁中保留 [llama.cpp 的 MIT 许可与版权声明](patches/llama.cpp-LICENSE.txt)。
