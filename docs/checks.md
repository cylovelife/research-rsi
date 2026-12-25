# 过程账本检查

从工程根目录运行，示例中的 `$work` 指向自己的研究工作区。将所需模板复制到工作区的 `research/` 下，按实际情况替换样例值和占位符。运行记录单独保存在每个 cycle 中。

| 任务 | 对应模板 | 检查范围 |
|---|---|---|
| 核对文献差异 | [novelty.json](../templates/novelty.json) | 检索记录、近邻标识、逐条差异、缺少直接近邻的理由 |
| 核对结果 | [results.json](../templates/results.json) | 分母、区间、多重比较和归因对照 |
| 检查投稿材料 | [checklist.json](../templates/checklist.json) | 必答项、原文位置和跳过理由 |
| 关联声明与证据 | [review.json](../templates/review.json) | [文件指纹、证据种类与暴露状态](evidence-review.md) |
| 记录与汇总运行 | [run.json](../templates/run.json) | 运行 ID、协议变化、模型调用量和失败计数 |

## 文献差异

```sh
PYTHONPATH=src python3 -m research_rsi.cli check-novelty "$work/research/novelty.json" --min-neighbors 3
```

记录检索串、来源和日期。每个近邻需要 DOI、arXiv ID 或稳定 URL，并写清它已证明什么、本研究多做了什么。没有同题工作时，填写 `no_direct_neighbor_reason`。工具只检查记录格式，无法验证检索是否全面，也不会访问外部链接。

近邻少于指定阈值、标识不合法、缺少差异或直接近邻的检索依据会阻止通过。`searched_at` 不能晚于当天。没有标记为已读的候选、检索串少于三条，或有同题近邻但候选不足五条时，工具会给出提醒。

## 结果

```sh
PYTHONPATH=src python3 -m research_rsi.cli check-results "$work/research/results.json"
```

计划数量应不小于执行数量。排除后至少保留一个分析单位，排除样本须记录理由。点估计应在区间内。多次检验须注明校正方法，归因声明须写负对照。分析样本少于 30 或估计值为 0、1 时会得到提醒。工具不会重新计算区间或检验统计量。

## 投稿清单

```sh
PYTHONPATH=src python3 -m research_rsi.cli audit-checklist "$work/research/checklist.json" --profile acm
```

可选择 `neurips`、`reforms` 或 `acm`。逐条填写原文位置，或标记 `not_applicable` 并给出理由。模板中的页码和章节是示意值。各套清单只概括部分要求，实际提交以对应机构的正式要求为准。

## 运行记录

```sh
PYTHONPATH=src python3 -m research_rsi.cli verify "$cycle"
PYTHONPATH=src python3 -m research_rsi.cli log-run "$cycle" --record "$work/run-001.json"
PYTHONPATH=src python3 -m research_rsi.cli report-runs "$cycle"
```

按[完整示例](quickstart.md)准备 `$cycle`。写入命令 `log-run` 向 `runs.jsonl` 追加一行，拒绝重复的 `run_id`。请保留失败运行。非零退出码会计入失败数，缺少指标会产生警告。

`report-runs` 将登记时的协议哈希与当前协议比对，并在 `max_model_calls` 为正时检查累计调用数。它无法确认运行时实际使用了哪些输入，也无法识别手工删除的行。请单独用 `verify` 校验冻结文件。时间和费用由执行环境控制。

## 汇总工作区

```sh
PYTHONPATH=src python3 -m research_rsi.cli audit-all "$work"
```

`audit-all` 在 `$work/research/` 中寻找前四种账本。如果目录不存在，则使用工作区根目录。运行记录由 `report-runs` 单独检查。

查看每一项的状态。缺失标为 `absent`。v0.6 起全部缺失返回 2。指定 `--ledgers <相对工作区目录>` 可显式定位而不改变证据根目录。用可重复的 `--require evidence|novelty|results|checklist` 指定必查项，必查项缺失返回 2。不会递归扫描同名文件。发现结构问题或账本解析失败时，汇总会标记 `blocked` 或 `invalid`，返回 2。单项命令遇到文件读取或格式错误通常返回 1。警告不会单独导致失败。
