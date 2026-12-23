# 怎样接到其他后端

[English](PORTING.md) · [项目首页](README_ZH.md)

## 判断能用哪一层

**只有网络接口。** 后端自己决定缓存生命周期、模型副本、KV 与采样。先在同一模型副本和同一缓存域上测试 direct、first、complete、serial。关注每条 cached_tokens、首字、整批墙钟时间和总输出量。只有输出内容相互独立，才适合把多个问题放进这一流程。多副本随机路由、缓存门槛未满足、工具或动态时间戳改变前缀、服务端已经合并请求，都可能让等待变慢。SDK 可复用 [代理示例](examples/agent.py)。

**能提供外部草稿。** 直接用目标模型自己的 tokenizer 处理原始请求，用原始 ID 和已提交的 ID 匹配。模型权重、分词表、KV 与采样器都由后端维护。普通 Transformer、稠密或 MoE 都能提出这种草稿。GDN、卷积、混合注意力、状态空间模型等还需逐项检查后端对部分接受和撤销的支持。仅支持一次一步解码的后端无法通过客户端获得多 token Verify。

**已有模型草稿或 MTP。** 先让 Lookup 给出至多一条候选。命中且执行划算时采用这条候选，未命中时回到后端原调度。一次只执行选定的一条。把草稿跨度与神经草稿实际执行步数分开，防止按最大复制长度申请不需要的模型中间缓冲。现有 MTP、DFlash 或多序列状态还需在目标后端实测。发布包未验证这些组合。

## 可选的快速升档

在正数 `--spec-l1-positions` 之外加 `--spec-l1-fast`，或用 `Lookup(prompt, fast_start=True)`、`lookup.begin(prompt_size, true)`。旧策略仍为默认。

若已生成的后缀至少匹配 8 个 ID，在完整扫描的桶里只有一个最长匹配位置，且该位置至少还有 63 个源 token，可直接尝试 K=63。扫描上限为 128 个位置，超过时关闭快速入口。拒绝、部分接受或额外目标 token 偏离原文后，重新匹配时先尝试 7。完整接受且保持对齐后，接下来依次尝试 31 和 63。每轮仍受原文余量、引擎授权和物理行预算限制。每个请求重新开始。

## 目标模型保留的职责

1. 每个请求创建独立状态。源只包含这次请求的不可变文本提示。视觉占位、提示重排、上下文滑动和跨请求缓存恢复需要重建或放弃查找状态。不能只凭前缀长度认定是同一请求。
2. 用已提交输出的末尾匹配。全局入口最少 8 个 ID，检查最多 128 个索引位置，哈希命中后仍比较 ID。若有已确认位置且已生成至少 32 个 token，可在预计位置前后 64 范围用至少 4 个 ID 尝试找回原文。同长且续写冲突时放弃该轮局部建议。Python 与 C++ 使用相同的 32 位哈希算法，命中后均核对原始 ID。
3. 将最长可验证 K、剩余输出预算、可用 KV 空间、锚点和额外目标 token 约束合并成 grant。连续接受、原文还足够长才逐档加宽。接近改写点时优先短提议。阈值是可调起点。若每轮还有一个 bonus，先为它留出预算。
4. 用目标后端的原始采样器逐位决定最终 token。只接受相等的连续前缀。第一个差异处保留目标选择。全接受时按后端协议产生 bonus。EOS、stop、输出预算、取消、语法约束、对数概率、KV、卷积和循环状态必须与实际提交同步。无法安全回滚时沿用已有解码路径。
5. 把真实接受数量交回提议器。取消或切换请求时释放索引。不同用户、任务及模型之间不传 token、答案或查找状态。服务端的缓存隔离需要单独落实。

## Python 调用顺序

长文本可在准备请求时调用 `state.prepare_index()` 提前建索引，默认在首次需要时建表。若进程已加载 NumPy，长度至少 4,096 且 ID 均在 uint32 范围内的提示会使用向量化哈希。纯 Python 路径计算相同的桶，CPU 成本高于旧版元组哈希。测量延迟时请计入准备时间。

```python
from l1_portable.draft import Lookup
from l1_portable.policy import Capacity

doc = list(range(300))                 # 演示用 token ID
state = Lookup(doc)
state.commit(list(range(40)))          # 已经由目标模型生成
limits = Capacity((2, 4, 7, 15), rows=2, positions=32, target_slots=(4, 6, 8, 16))
p = state.propose(grant=12, capacity=limits)
assert p.ids == tuple(range(40, 47))

# 例中目标只接受前两项，随后给出一个替换 token 999。
# 集成时用真实验证结果替换此行。
state.commit([40, 41, 999], accepted=2)
assert not state.propose(7, limits).ids
state.commit([42, 43, 44, 45])         # 后端普通步继续，恢复到原文
assert state.propose(7, limits).nearby
state.discard()                        # 放弃尚未执行的提议
```

`commit` 的 ids 必须是自上次提交以来的新增输出。实际接受数只包含其中通过验证的草稿。重放、异步撤回和取消时不要伪造提交。处理新请求需重新建对象。只有 `propose` 返回非空时需要显式解决上一次提议。

## C++ 与批量限制

`include/l1_lookup.hpp` 中的 `Lookup::begin(prompt_length)` 在首轮预填充后调用。`next(prefix, last, grant, capacity)` 接收“不可变源 + 已提交输出除最后一个 token”及单列的最后一个 token。返回的 offset 和 length 指向输入原文，不借用临时数组。给后端的草稿为 `prefix[offset:offset+length]`。验证后调用 `accept(accepted_count)`，取消或释放序列时调用 `end()`。同一槽位用于新任务时必须重新 begin。

对于矩形验证图，检查 `物理行数 × 每行实际槽位 + 其他占用 ≤ 位置预算`。每行实际槽位包含锚点和图补齐。若 K=4 实际跑 6 列，应传 {4,6}。每行不同宽度的打包验证器要用后端的实际成本函数计算 grant。不要把其他请求占据的列重复计入。单个请求上的窗口测量不能直接决定混批的选择。

```cpp
#include "l1_lookup.hpp"
const l1_portable::Width widths[] = {{2,4}, {4,6}, {7,8}, {15,16}, {31,32}, {63,64}};
const l1_portable::Capacity limits{8, 256, 0};
const auto available_k = limits.fit(63, widths, 6);  // 31
```

llama.cpp 示例补丁用该回调中参与草稿的行数，每行按 K+1 分摊经验预算。它不接管整张图或其他类型请求的调度。针对带图补齐的后端要从调度器传入真实行数、支持的路由及剩余容量。源码中的 `SPC_DBG` 只记录 K、附近恢复标志和行数。完整上游调试日志可能包括提示文本，诊断只用合成材料。

## 迁移到 vLLM、SGLang 或其他后端

可以先跑标准流式工作流。再从目标版本的草稿接口读取已提交 token，并按上面的协议接入。Python 逐条从 GPU 拉回所有 ID 可能引入同步。优先使用已有的 CPU 镜像、批量原生接口和后端计时。本文没有给出这些后端可直接套用的源码补丁。

- [vLLM 的动态投机解码](https://docs.vllm.ai/en/latest/features/speculative_decoding/dynamic_speculative_decoding/)按并发分段选择 K。[Suffix Decoding](https://docs.vllm.ai/en/latest/features/speculative_decoding/suffix/)已有接受表现和批量相关的调节能力。移植时应先与这些内置方案比。
- [vLLM 的前缀缓存](https://docs.vllm.ai/en/stable/features/automatic_prefix_caching/)主要减少预填充。[Anthropic 的缓存说明](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)解释了为什么首条开始输出之后再放行有时有用。实际 API 还需使用对应供应商规定的缓存标记和接口。
- [llama.cpp 草稿实现](https://github.com/ggml-org/llama.cpp/blob/7b923e60af99239b876f33c192b736623ab573cf/common/speculative.cpp)支持多种草稿，补丁只在显式启用时改变 ngram-simple 路径。[llama-cpp-python](https://github.com/abetlen/llama-cpp-python/blob/main/llama_cpp/llama_speculative.py)也有自己的 Prompt Lookup。
- [CopySpec](https://aclanthology.org/2025.emnlp-main.1337/)已提出将上下文复制与投机解码结合。[NInfer-all 的参数说明](https://iamwavecut.github.io/ninfer-all/docs/server-options.html)也有跟随复制位置、编辑后附近恢复和分模型草稿上限。这里的独立实现用于移植和实验，不主张这些基本概念首创。
