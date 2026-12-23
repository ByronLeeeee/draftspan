# DraftSpan Edit 实验复现

[English](README.md) · [实测结果](RESULTS_ZH.md) · [原始数据](data/)

1. 在 Linux 编译机上准备 CUDA 12.6、GCC 11、CMake 和包含提交 `5c9cd370bbf6c9fa4aaf4a73fd28c89df47d6098` 的 llama.cpp 仓库。在 DraftSpan 根目录执行 `bash experiments/a100/build.sh /path/to/llama.cpp /path/to/new-out`。使用全新输出目录和 LF 换行。脚本将生成两版 SM80 服务端，配对测试使用 general.gz。原始实验使用增量构建，独立构建的文件哈希可能不同。
2. 在 [Colab](https://colab.research.google.com/github/ByronLeeeee/draftspan/blob/main/experiments/a100/policy.ipynb) 选择一张 A100，按顺序执行英文示例。上传 general.gz 至 /content，将 SERVER_SHA 设为可信编译机打印的未压缩可执行文件摘要。模型约 38.4 GB。基准沿用合成中文合同及英文问答。英文自由措辞无法触发本版中文替换规则。
3. 下载 paired.zip 并释放实例。运行 `python experiments/a100/report.py paired.zip`，也可直接用 `python experiments/a100/report.py experiments/a100/data/paired` 汇总已发布数据。CSV 与输入并列。比较同开 MTP 的配置请读 stockmtp_gain_pct 和 fastmtp_gain_pct。
4. 原生、Fast、Edit 分别开关 MTP。Edit 采用编辑副本、灵活尾段和共享位置预算。服务逐一预热，第二轮反转模式及题目顺序。单路按总输出量除以总解码时间计算，混批按总输出量除以整批墙钟时间计算。用逐请求哈希、输出量和总耗时判断实际收益。

早期筛查使用 data/policy2 和 data/general。第一版固定识别特定的期限词对，第二版按条款或全文解析引号内的任意替换词对。早期脚本和运行顺序详见[英文说明](README.md#earlier-screening-runs)。
