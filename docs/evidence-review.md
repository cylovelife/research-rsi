# 声明与证据的本地检查

`audit-review` 是只读辅助工具，检查文件存在性、SHA-256、声明引用、证据类型与声明的暴露要求；不执行文件、不访问网络、不修改稿件，也不评判科学正确性。

复制 `templates/review.json` 到本地研究记录目录，填写实际声明、适用范围与原文件指纹。模板故意没有可通过的虚构指纹。路径相对显式指定的 workspace；允许指向 workspace 内的兼容软链，拒绝绝对路径、上溯和逃逸软链。账本本身也须位于 workspace 内。

```sh
PYTHONPATH=src python3 -m research_rsi.cli audit-review /absolute/workspace/research/review.json --workspace /absolute/workspace
```

从工程根目录使用 Python 3.11+。退出码：0 = 结构一致；2 = 检出不一致；1 = 输入/读取错误（命令参数错误按 argparse 返回 2）。JSON 输出同时列出全部可核对的问题。已有 `init-cycle`、`freeze`、`verify` 命令保持不变。

| 声明 kind | 至少一项对应证据 kind |
|---|---|
| theory | proof |
| numerical | numerical |
| empirical_effect | empirical |
| source_execution | execution |
| novelty | literature |
| submitted | platform_submission |
| published | public_record |
| peer_decision | decision_record 和独立的 submitted_manuscript |
| user_reported_submission | user_report |

`source` 可作附加背景，但不能独自满足上述声明。每项证据有 `id/path/sha256/kind/exposure`；exposure 是 development、unseen 或 not_applicable。每项声明有 `id/text/kind/scope/evidence_ids`，可选 `requires_unseen` 默认为 false。要求未暴露评估的声明必须引用匹配类型、指纹有效且声明为 unseen 的证据；仅增加无关的 unseen 来源不能通过。

这些都是必要的结构条件：随便把普通文档标成 proof、把开发结果标成 unseen，工具不能从字节判断其真假。来源审读、评估设计、统计单位、原创性和平台真实性必须由研究者与 Agent 核实。数值日志不直接支撑经验收益；编译回执不支撑平台提交；用户报告可以被忠实记录而无需伪造平台回执。0 也不表示允许公开代码。

可运行的最小账本见 [test_review.py](../tests/test_review.py)。该文件用临时目录生成证据，并演示文件被改写、证据类型不匹配以及开发数据被误标为未见评估时的检查结果。

## v0.6 原句与比较关联

[可执行示例](workflow.md)沿用 schema 1。顶层可填 `manuscript`，指向相对工作区的 UTF-8 源文件。工具逐条查找唯一的 `claims[].text`，输出本次稿件 SHA-256 和行号。缺失或多次出现时，用包含必要上下文的原文重新定位。稿件 hash 是当次读数，若需要固定某版稿件，另保存版本快照和本次报告。

声明可同时填 `results_id` 与非空 `comparison_ids`。前者必须出现在同一声明的 `evidence_ids`，指向指纹匹配的结果账本，后者列出其中实际比较的 ID。需要独立评估时，关联结果也须声明为 unseen。数字、方向、单位、范围和因果解释仍需逐句核对。小样本等警告可随结果透传，只有错误会阻断。

## v0.6.1 的逐项数值核验

[示例账本](../examples/paper/records/review.json)在唯一原句上绑定两个数。`links[].comparisons` 透传 [区间方法、分母依据和统计量来源](checks.md)，旧表没有的字段留空。`claims[].value_checks` 可省略。启用时逐项填写，例如原句中的第二个数字是变化量：

```json
{"index": 2, "comparison_id": "delta", "field": "estimate", "decimals": 0}
```

- `index` 从 1 开始，按原句中出现的数字顺序计数，每个位置只能绑定一次。相同显示值仍用各自的序号和比较 ID。须有唯一正文原句、完整的数字和已关联的比较。`field` 可选 `estimate`、`ci_low`、`ci_high`、`numerator`、`denominator` 及 `n_planned/n_executed/n_excluded/n_analyzed`。计数字段精度为 0。
- `decimals` 为 0 至 15 的整数。按十进制四舍五入，恰好一半时远离零，核对小数位和正负号。支持英文千分位、普通十进制、减号 `-` 或 `−`。科学计数法不能绑定。日期、编号和引文也可能计入序号。
- 无后缀时用原值。`%` 或 `％` 将 `proportion` 乘 100，`percent` 保持原值。`pp`、`百分点` 或 `个百分点` 将 `fraction_delta` 乘 100，`pp` 保持原值。其他表头、文字、公式和单位语义由人核对，不支持任意倍率或符号翻转。
- 输出 `value_checks` 的原字面值与 `verified`。`unchecked_indices` 列出尚未核实的数字位置，含未绑定及失败项。即使返回 0，也只核实已绑定的数字。对照顺序、触发条件、因果措辞和选择比较 ID 的正确性仍需回读原件。

## 同行决定

`peer_decision` 需要声明级 `verified_on`（复核日，YYYY-MM-DD）。同时关联指纹有效且内容不同的决定记录和实际送审稿。可用带来源、日期的作者页核读记录，说明凭据等级。`manuscript` 仍只接受 UTF-8 文本，送审 PDF 作为二进制证据引用。工具不联网，不能认证平台或判断拒稿原因。另记各评审意见与后来补做的分析。仅有投稿回执或公开预印本不能证明同行决定。
