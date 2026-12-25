# 从一篇论文到下一次方法改进

v0.6 只需要 Python 3.11+。从仓库根目录运行以下两段示例。合成结果用于测试数据通路，包括模拟的未见任务标记和区间。不能拿它们说明流程有效。

## 从关键原句追溯结果

```sh
export PYTHONPATH="$PWD/src"
python3 -m research_rsi.cli audit-all examples/paper --ledgers records --require evidence --require results
python3 -m research_rsi.cli audit-review examples/paper/records/review.json --workspace examples/paper
```

[示例原句](../examples/paper/draft.md)在第 3 行。[声明账本](../examples/paper/records/review.json)把这句话关联到[结果账本](../examples/paper/records/results.json)的比较 `delta`。查看 `links` 中的原句位置、适用范围、计划/执行/排除/分析分母、单位、估计值和区间。`value_checks` 分别校验 12 和 −2，`unchecked_indices` 应为空。此例只有 12 项任务，保留小样本警告。再回到原件检查负数代表错误数减少，检查陈述有没有暗示新任务上的收益。

旧版账本继续可用。新增字段都是按需填写的关联，未登记的内容不会被自动发现。外部写作流程可以直接使用[论文证据指引](../skills/research-rsi/references/paper-evidence.md)。单篇论文只做必要的核对。没有独立写作 Skill 也可以完成两个示例。

## 评估一项改动并恢复旧版本

```sh
export PYTHONPATH="$PWD/src"
work=$(mktemp -d)
cycle="$work/cycle"
cp -R examples/workflow "$cycle"
python3 -m research_rsi.cli audit-cases "$cycle"
python3 -m research_rsi.cli freeze "$cycle"
python3 -m research_rsi.cli verify "$cycle"
python3 -m research_rsi.cli evaluate-workflow "$cycle"
python3 -m research_rsi.cli record-decision "$cycle" adopt --reason "Synthetic export test only"
python3 -m research_rsi.cli export-revision "$cycle" candidate "$work/new.md"
python3 -m research_rsi.cli export-revision "$cycle" baseline "$work/old.md"
cmp "$cycle/candidate.md" "$work/new.md"
cmp "$cycle/baseline.md" "$work/old.md"
```

预期输出中 `gain=2`、`cost_increase=1`、`eligible=true`。两个 cmp 都应成功。示例预填了结果以便离线回放。实际评估先冻结再收集结果，每次变更协议或输入都另建 cycle。

### 案例与冻结输入

- [cases.json](../examples/workflow/cases.json) 记录开发案例。每条有全局稳定的任务 ID、论文 ID、阶段、失败类型、实际观察、建议改动和来源路径与 SHA-256。路径相对案例目录。用 `snapshot <原件> <新路径>` 复制最小证据并取得指纹，保留其来源说明。只读的 `audit-cases <目录> [更多目录]` 按失败类型汇总，不能据此推断发生率。
- [protocol.json](../examples/workflow/protocol.json) 使用协议 schema 3，冻结回执沿用 schema 2。可选的 `workflow` 启用配对评估。将 `baseline` 和 `candidate` 填成两个版本的相对文件名，连同 `cases.json`、案例来源、必要的评分规范一起放进 `inputs`。多文件改动可以冻结一个版本化归档。评估者独立保管未见材料，协议只列任务标识。不能让候选改写任务或评分规则。
- 主指标名在 `primary_metric`，样本单位固定为 `task`。在 `workflow` 中预设 `tasks`、`direction`（higher 或 lower）、正数 `min_gain`、`cost_metric` 和 `max_cost_increase`。额外质量约束可写成 `"guards": {"omissions": 0.02}`，表示误删比例的增幅上界为 0.02。各指标都用原单位，成本和质量风险越低越好。金额、分钟、比例分别注明单位。协议的文字判据要与数值要求一致。
- 冻结时核对开发案例与评估任务 ID 互斥，无法证明不同 ID 一定独立。按相同模型和预算配对评估，保留原始产物、失败和评阅记录。超时或失败按事先规则计分，不能静默删除。运行日志另用 `report-runs` 复核。

### 配对结果和决策

[results.json](../examples/workflow/results.json) 复用[结果账本](checks.md)。顶层 `protocol_sha256` 对应冻结回执的 `files["protocol.json"]`，`exposure` 如实记录是否 unseen。每个比较的 `pairs` 按任务 ID 给出 [基线值, 候选值]。ID 为 `primary`、`cost`，额外质量指标各有唯一 ID，metric 与 guards 的键相同。所有比较的估计值和区间均按**候选减基线**填写，工具复算逐任务差值的均值。样本不足、代价过高、遗漏任务、协议变化和暴露不符都会影响采纳。

`evaluate-workflow` 只读。它检查完整配对、至少 8 个任务、声明未见、主指标收益区间下界达到预定收益、成本和质量风险区间上界未超过预定上限。主指标越低越好时，收益下界为差值区间上界的相反数。显式标明类型时，主指标、成本和质量约束均须用 `confidence`。旧表未标类型时保留原检查，不能据此断言它使用了置信区间。区间由评估者按任务结构计算，CLI 不验证推断方法、评分真实性或数据隔离。退出码 0 说明符合记录条件，2 表示未达到门槛，输入错误返回 1。

`record-decision` 由研究者给出状态和理由，首次创建 `decision.json`。采纳时重新核验，不满足条件不会写入。可按实情记录 `reject`、`inconclusive`、`stopped`，缺结果也可保留有效冻结周期的终止决定。相同路径不会覆盖。更改决定另起一个 cycle 并交代来源。

`export-revision` 将已采纳的候选或留存的基线导出到新文件。候选导出重新核验冻结记录和结果指纹。恢复基线只需要匹配原决策的协议和基线，可在候选或结果损坏时使用。核对当前主文件与已部署版本，保留后续修改，再把变更合入相应维护源。工具不执行补丁、不覆盖在用 Skill、不上传。保留整个周期及独立备份，本地指纹不能防止整套记录被替换。
