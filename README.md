# Research RSI

Research RSI 帮研究者回答三个问题：实验运行前约定了什么，实际用了哪份输入，哪些证据能支持论文里的结论。

项目包含一个离线 Python CLI 和一套可独立阅读的科研方法与 Agent Skill。CLI 负责校验文件和账本，研究者负责审读证据、解释结果和决定是否采纳改进。当前版本为 **0.6.1**，需要 Python 3.11+，运行时仅使用标准库。

## 从论文写作到方法改进

先在单篇研究中把关键原句对回真实证据。若不同论文反复出现相同错误，保留失败案例、原流程和候选改动，在未参与设计的任务上配对比较，记录决定并保留恢复路径。

[两个可运行示例](docs/workflow.md)覆盖原句核验、跨论文案例汇总、流程评估和版本恢复。v0.6 保留旧协议和账本，新增字段仅在需要时使用。**兼容性变化**是 `audit-all` 在四类账本全缺时返回 2。若使用独立写作 Skill，由它主导单篇研究，按[交接指引](skills/research-rsi/references/paper-evidence.md)复用记录。

v0.6.1 支持[逐项核对原句里的数字、关联同行决定与送审稿](docs/evidence-review.md)。[结果与运行检查](docs/checks.md)区分分析样本数与估计分母，标明区间来源。新协议默认禁止模型调用，旧协议中的零仍表示未设上限。

## 快速开始

在仓库根目录运行，无需安装。

```sh
work=$(mktemp -d)
cycle="$work/cycle-001"
export PYTHONPATH="$PWD/src"
python3 -m research_rsi.cli init-cycle "$cycle"
cp examples/title-matching/protocol.json examples/title-matching/pairs.csv "$cycle/"
python3 -m research_rsi.cli freeze "$cycle" --anchor "$work/anchors.jsonl"
python3 -m research_rsi.cli verify "$cycle"
```

看到 `Integrity verified: 2 files` 表示协议和样例输入与本地冻结回执一致。[完整示例](docs/quickstart.md)接着用两对标题演示如何登记运行，以及输入改动后如何定位错误。

实际研究中，在新建的 `protocol.json` 中填写问题、基线、候选、样本单位、采纳和停止条件，将评估文件放在该目录下并列入 `inputs`。冻结后如需更改，另建一个 cycle。请将真实实验记录保存在仓库外。

## 按任务查资料

| 要做的事 | 入口 |
|---|---|
| 设计研究并记录决策 | [科研方法](skills/research-rsi/references/methodology.md) · [迭代记录](skills/research-rsi/references/cycle-contract.md) · [论文模板](templates/paper.md) |
| 从选题走到复现与投稿 | [阶段指南](skills/research-rsi/references/stage-guide.md) · [证明与数值复核](skills/research-rsi/references/formalization.md) |
| 检查文献、统计、投稿清单和运行记录 | [过程检查](docs/checks.md) · [全部模板](templates/) |
| 验证一项声明引用了什么证据 | [证据检查](docs/evidence-review.md) · [证据模板](templates/review.json) |
| 让 Agent 接续研究并评估流程改进 | [Skill](skills/research-rsi/SKILL.md) · [执行步骤](skills/research-rsi/references/operating-loop.md) · [流程自评](skills/research-rsi/references/evaluation.md) |

如需在支持 Skill 的宿主中使用，将 [skills/research-rsi](skills/research-rsi/) 整个目录放入宿主的 Skill 目录，保留 `references/`。CLI 可单独使用。运行 `PYTHONPATH=src python3 -m research_rsi.cli --help` 查看全部命令。

## 如何解读结果

- `verify` 核对协议、输入和回执。可选锚点帮助发现单独改写的回执，无法提供独立的预注册时间证明。
- `audit-all` 汇总已有的四类工作区账本。请逐项检查 `absent`，运行台账另用 `report-runs` 查看。
- 工具不会执行协议中的命令或调用模型。通过检查只能说明记录的结构一致。原创性、统计设计、留出集隔离和实际收益仍需独立评估。

## 开发与验证

源码位于 [src/research_rsi](src/research_rsi/)，行为用例位于 [tests](tests/)。开发检查另需 pytest 与 Ruff。

```sh
PYTHONPATH=src python3 -m pytest -q
ruff check src tests
ruff format --check src tests
```

[同步范围与复现边界](docs/github-delivery.md)

## 许可证

本仓库的代码和随附文档采用 [MIT License](LICENSE)。
