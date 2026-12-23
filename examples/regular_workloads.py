"""Write one JSON object per batch of synthetic requests, in benchmark order."""

import json
import sys

sys.stdout.reconfigure(encoding="utf-8")


def doc(n, i):
    return "\n".join(
        f"第{j}条 第{300 + j + i * 53}批货物应送达苏州市指定仓库，签收后应于当日通知承运人，运费为人民币4800元。"
        for j in range(1, n + 1)
    )


data = {}


def add(k, text, limit):
    data[k] = dict(text=text, limit=limit)
    return k


def edit(k, n, i, count):
    ids = [1 + int((j + 0.5) * n / count) for j in range(count)]
    head = f"完整输出以下全部条款，不作解释。仅将第 {'、'.join(map(str, ids))} 条的“苏州市”改为“广州市”。"
    return add(k, head + "\n" + doc(n, i), n * 65)


add("warm", "用一句话描述春天。", 32)
add(
    "copy",
    "逐字复述以下全部条款，保留原有编号与格式，不要省略或解释。\n" + doc(96, 0),
    4800,
)
edit("sparse", 48, 2, 3)
add(
    "open",
    "请详细说明城市空间布局如何影响公共交通的发展，从需求、成本及可达性三个角度展开，并举例说明。",
    512,
)
questions = [
    "海洋温度变化",
    "植被类型",
    "城市化",
    "降水量",
    "森林火灾",
    "水土流失",
    "湿地保护",
    "河道治理",
]
for i in range(8):
    add(
        "o" + str(i), f"请从多个角度解释{questions[i]}对区域生态的影响并给出例子。", 192
    )

for k, head, i in [
    ("one", "第37条的仓库地点调整为杭州市，其余内容一字不改。", 30),
    (
        "rewrite",
        "请重写第26条，改成由收货人自行提货，费用由其自行承担，其他条款照抄。",
        31,
    ),
    ("insert", "在第28条后新增第28-1条，写约150字的货物保险条款。其余逐字保留。", 32),
    ("delete", "整段删除第25条至第35条（含），保留后续原编号，其他内容一字不改。", 33),
    ("multi", "将第16、43、65条的金额调至6000元，其他各条一字不改。", 34),
]:
    add(k, "请输出修订后的全部合同条款，不作解释。" + head + "\n" + doc(80, i), 4100)
for i in range(8):
    add(
        "p" + str(i),
        f"第{10 + i}条改由买方直接提货，保留其他条款原文。请输出修改后全文，不作解释。\n"
        + doc(28, 50 + i),
        1600,
    )
add("warmcopy", "请复述所有内容，不作解释。\n" + doc(16, 88), 680)
for i, topic in enumerate(
    [
        "高速铁路如何改变区域经济和人口流动",
        "民事诉讼中证据链与举证责任的关系",
        "软件项目中性能和可维护性之间的关系",
        "如何通过错峰用电降低城市电网负荷",
    ]
):
    add("qa" + str(i), "请详细分析" + topic + "，分三点说明并给出例子。", 384)
for i, t in enumerate(
    [
        "车辆调度",
        "合同管理",
        "旅行规划",
        "农业灌溉",
        "课堂教学",
        "博物馆展览",
        "工厂排班",
        "阅读笔记",
    ]
):
    add("q" + str(i), "请举例说明如何改进" + t + "，需要考虑哪些现实因素？", 192)
for i in range(1, 4):
    add("again" + str(i), data["rewrite"]["text"], 4100)
for i, head in enumerate(
    [
        "把第15条改写为买方可在到货后五日内提出异议，解释逾期的处理办法。其他条款照抄。",
        "将第43条改写为乙方负责运输并投保，具体文字自行拟定，其他内容逐字保留。",
        "请把第21条和第52条分别改成关于延迟交付和货物毁损赔偿的条款。其余原样保留。",
        "请将第33至35条重写为更合理的交货、验收和付款安排，保留原先编号和其他全部条款。",
    ]
):
    add(
        "free" + str(i),
        "请输出修订后的全部合同条款，不作解释。" + head + "\n" + doc(80, 40 + i),
        4100,
    )
for i, head in enumerate(
    [
        "从第8条起，所有条款末尾加上“含税”两个字。",
        "从第10条开始，每一条都把运费调整成5300元。",
        "每个条款前面加上一个短横线和一个空格。",
    ]
):
    add(
        "stress" + str(i),
        "请输出修订后的全部合同条款，不作解释。"
        + head
        + "其余文字不变。\n"
        + doc(64, 90 + i),
        3500,
    )


def run(k, keys):
    requests = [
        dict(
            model="qwen",
            temperature=0,
            stream=True,
            seed=42,
            enable_thinking=False,
            max_tokens=data[key]["limit"],
            messages=[dict(role="user", content=data[key]["text"])],
        )
        for key in keys
    ]
    print(
        json.dumps(
            dict(task=k, warmup=k.startswith("warm"), requests=requests),
            ensure_ascii=False,
        )
    )


for k in [
    "warm",
    "warmcopy",
    "open",
    "qa0",
    "copy",
    "one",
    "rewrite",
    "delete",
    "insert",
    "multi",
    "sparse",
    "qa1",
    "qa2",
    "qa3",
]:
    run(k, [k])
for k in [
    "again1",
    "free0",
    "stress0",
    "free1",
    "again2",
    "stress1",
    "free2",
    "free3",
    "stress2",
    "again3",
]:
    run(k, [k])
for k, keys in [
    ("open8", ["o" + str(i) for i in range(8)]),
    ("edit8", ["p" + str(i) for i in range(8)]),
    ("mixed8", [("p" if i % 2 else "o") + str(i) for i in range(8)]),
    ("qa8", ["q" + str(i) for i in range(8)]),
]:
    run(k, keys)

for j in [1, 2]:
    for k, keys in [
        ("edit8", ["p" + str(i) for i in range(8)]),
        ("mixed8", [("p" if i % 2 else "o") + str(i) for i in range(8)]),
    ]:
        run(k + "_" + str(j), keys)
inventory = "\n".join(
    f"记录 {j:03d} 仓库编号 {6000 + j}，本批物品入库后应完成盘点，状态为待复核，审核员签字后归档。"
    for j in range(1, 41)
)
for k, desc in [
    ("rows", "请把每行中的待复核替换为已验收，其他内容原样输出。"),
    ("local", "仅把第18行的待复核替换为已验收，其他记录全部原样输出。"),
    ("prose", "请逐条检查，重写第12行和第13行，增加关于清点数量的说明。其余内容照抄。"),
]:
    add(k, desc + "\n" + inventory, 2300)
    run(k, [k])
