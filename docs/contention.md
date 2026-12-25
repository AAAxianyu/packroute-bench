# 先补哪一道工序？

[离线尝试](../field-data/contention/index.html) · [全部可选分支](../field-data/contention/comparison.json) · [顺序脚本交互](../field-data/contention/greedy/exchange.jsonl) · [先查两项脚本交互](../field-data/contention/scarce/exchange.jsonl)

两个不同订单的中间工序在传表时丢失，已登记的后续工序禁止移动。剩余任务都有公开的工时映射与设备空档。立即占用最早能结束的设备，可能会让另一项任务无法按时接上自己的后序。

## 使用

从产品根目录执行。可以换成其他工作簿编译的基础任务、合法 JSON 交接件或六列 CSV。省略 --plan 时采用该任务的第一份合法参考。输出目录需为空或不存在。

~~~sh
packroute field contention evidence/tasks/tarigan-base work/windows --plan field-data/contention/case/clean.json
packroute field verify-contention work/windows
packroute field verify-interact work/windows/case work/windows/greedy
packroute field replay work/windows/case work/windows/scarce/run
packroute field contention evidence/tasks/lake-base work/windows-lake
~~~

打开 work/windows/index.html，分别试 24 号先取 M1、先取 M2、让 49 号先占 M1，然后点“重试”。每条第一步与第二步都来自实际 Desk 运行和终局评分。浏览器只切换已复核的分支，不改变原始计划，也不会产生新训练记录。包含输入明细的页面按来源在本地保管。

## 示例

Tarigan 的真实模型交接件有 4,971 对符合初选条件的工序。第 3,171 对是 24 号和 49 号订单各自的第一道工序。二者都在中间环节丢失，后序已排定。

| 待补行 | 最早允许开工 | 后序开工 | 可选机台的首个连续空档 |
|---|---:|---:|---|
| 24 / 1 | 24,192,000 | 46,378,192 | M1 从 32,926,608 至 36,850,908，M2 从 40,360,104 至 45,532,504 |
| 49 / 1 | 8,640,000 | 38,748,144 | 仅 M1 从 32,926,608 至 38,748,144 |

以上单位均为 tick。24 号若先占 M1，49 号还需 5,821,536 tick，即使紧接开工也会超过后序 3,924,300 tick。49 号优先使用 M1，24 号使用 M2，就能同时交付。先补 24 号但主动让出 M1 也能成功。Lake 替换材料会得到第 178/248 对，订单位置为 319/2 与 577/2，无需改变策略代码。

## 限制与复核

仅处理 base 基础排程。最多 400 个非末道位置，每处最多 16 台合格机器，最多检查 40,000 对。按订单号与位置升序组合两条非末道记录，限定不同订单且至少一台合格机器相同。先移除两条记录，从其余固定日历计算每台机器的首个合法空档。第一条记录按最早完工、开工、机台字符串比较，也单独按最早开工、机台字符串比较。要求两种选择都使第二条记录没有空档。先调查两条，选可用机台数更少的记录，同数按原顺序，能补齐时才算命中。找到首例即止。无例或规模超限会明确报错，不放宽筛选条件。此例经过有意挑选，不能推断总体频率。

选例器使用合法交接件构造退单。执行器仅收到 B 的当前公开消息。两条确定性脚本一条依次调查并立即写入，另一条先调查两项再写入。每次修改后复核，无法继续则提交部分成果。两条分别在 6 和 9 步提交，命中 1/2 和 2/2。它们走外部输入同一条未认证的脚本回放通路，未调用 MLX，不参与正式两个矩阵、工作区计数或训练。脚本不会把原表当作决策输入。额外的可操作分支由工具枚举，使用独立业务检查与过程判据。

verify-contention 会复算首例、事件、全部分支和两条公开决策序列，再分别执行交互核对和 field replay。使用发行示例的独立锚点如下。

~~~sh
packroute field verify-contention field-data/contention --anchor 4cb97e77d1854e3325faa1191fc89dded71a44f4e627b7f391ffc9c98b36b076
~~~
