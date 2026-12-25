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

### 估计的分母与范围

结果账本沿用 schema 1。每项比较可按需补充以下字段，无关的模板字段直接删去。

- `n_analyzed` 始终按执行数减排除数计算。`denominator_basis` 取 `planned`、`executed` 或 `analyzed`，分别按计划、执行或分析数派生 `denominator`。自填分母须与派生值一致。未指定依据时，追溯报告返回空分母。
- 比例可登记非负整数 `numerator`，不得大于分母。此时必须指定依据和 `unit`，用 `proportion` 记录比例或 `percent` 记录百分数。工具按原精度核对比值，展示时再舍入。差值不要填分子。
- `ci_method` 写实际算法和适用范围。`interval_kind` 区分 `confidence` 置信区间、`identification` 识别界、`sensitivity` 敏感性范围、`exact` 有限对象的精确值。仅 `exact` 接受两端和估计完全相等，其余类型和旧表仍要求正宽度。不能靠选 `exact` 跳过抽样不确定性。
- `statistic_source` 记录计算口径和来源位置，`contrast` 写谁减谁，`trigger` 写适用条件。`unit` 是数值单位，`sample_unit` 是抽样单位。`direction` 仅表示指标偏好。

例如计划 10 项、完成 9 项、排除 0 项，确认 4 项合格。全清单已确认比例为 4/10，未知项带来的识别界为 [4/10, 5/10]。只问已读项时为 4/9。两者的分析数都是 9，应使用不同的比较 ID。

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

`init-cycle` 创建协议 schema 3，默认 `max_model_calls: 0` 表示禁止调用。省略该字段或填 `null` 表示不限。正整数为可用总次数。旧协议 schema 1/2 中的零仍按不限处理，报告标记 `unbounded (legacy zero)`。请另建周期调整上限，保留旧回执。

`report-runs` 将登记时的协议指纹与当前协议比对，累计所有登记调用，包括失败运行。新协议每行须明确填写非负整数 `model_calls`。缺少次数会拒绝追加。累计超限或已有记录的次数无效会阻断报告，已追加的记录保留。工具无法确认运行时实际使用了哪些输入，也无法识别手工删除的行。请单独用 `verify` 校验冻结文件。时间和费用由执行环境控制。

## 汇总工作区

```sh
PYTHONPATH=src python3 -m research_rsi.cli audit-all "$work"
```

`audit-all` 在 `$work/research/` 中寻找前四种账本。如果目录不存在，则使用工作区根目录。运行记录由 `report-runs` 单独检查。

查看每一项的状态。缺失标为 `absent`。v0.6 起全部缺失返回 2。指定 `--ledgers <相对工作区目录>` 可显式定位而不改变证据根目录。用可重复的 `--require evidence|novelty|results|checklist` 指定必查项，必查项缺失返回 2。不会递归扫描同名文件。发现结构问题或账本解析失败时，汇总会标记 `blocked` 或 `invalid`，返回 2。单项命令遇到文件读取或格式错误通常返回 1。警告不会单独导致失败。
