# 更新记录

[English](CHANGELOG.md) · [项目首页](README_ZH.md)

## 尚未发布

- 新增可选的[规律修改策略](include/regular_edits.hpp)、合成请求生成器和[两次 RTX 6000D 对照](RESULTS_ZH.md#regular-edits-v5)。
- 增加独立的 [DraftSpan Edit 六组 A100 实验](experiments/a100/RESULTS_ZH.md)、原始数据及英文 Colab 示例。
- 为 llama.cpp v1.2.0 增加独立补丁，保留旧版复测入口。CI 检查两个固定版本和上游 master。
- 增加 Linux 和 Windows 持续集成，覆盖 Python、C++、补丁头文件一致性和打包。
- 支持内容过滤、仅推理片段和用量分片重复结束标志。探针排名排除无正文或被过滤的响应。
- 发送前检查密钥，统一命令行 UTF-8 输出，并保护并发首个增量回调。
- 统一 Python 与 C++ 的查找哈希，支持提前建索引，并在 llama.cpp 补丁中防御零草稿上限。
- 默认使用英文文档，中文文件使用 `_ZH` 后缀。

## [0.1.1](https://github.com/ByronLeeeee/draftspan/releases/tag/v0.1.1)

为仓库和 Python 包添加 MIT 许可。公布 RTX 6000D 原型实测结果、测量方法和汇总数据。

## [0.1.0](https://github.com/ByronLeeeee/draftspan/releases/tag/v0.1.0)

首次发布请求内原文查找、共享前缀调度、Python 适配器、C++17 头文件、llama.cpp 补丁和可移植基准。
