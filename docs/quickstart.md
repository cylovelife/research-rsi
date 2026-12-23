# 用两对标题验证冻结流程

在仓库根目录运行以下命令。示例只需 Python 3.11+，使用临时目录存放本地记录。两对标题是手写样例，用于演示操作，不能据此推断真实数据上的效果。

## 1. 创建并冻结

先用 `init-cycle` 生成草稿和决定记录。这里用[填好的教学协议](../examples/title-matching/protocol.json)替换新生成的空草稿，再放入[输入文件](../examples/title-matching/pairs.csv)。实际使用时应在看到结果前填写自己的协议。

```sh
work=$(mktemp -d)
cycle="$work/cycle-001"
export PYTHONPATH="$PWD/src"
python3 -m research_rsi.cli init-cycle "$cycle"
cp examples/title-matching/protocol.json examples/title-matching/pairs.csv "$cycle/"
python3 -m research_rsi.cli freeze "$cycle" --anchor "$work/anchors.jsonl"
python3 -m research_rsi.cli verify "$cycle"
```

预期看到 `Integrity verified: 2 files`。这两个文件是协议和 CSV。回执 `freeze.json` 还记录了 Python 环境和回执哈希。可选的 `--anchor` 在另一个文件中追加回执哈希。锚点包含本机路径，需保留在本地。要获得独立的时间证据，需要另行存档。

## 2. 运行示例并登记

以下 Python 代码实际比较标题并写出运行记录。CLI 只读取这份记录，不执行协议或记录中的命令。

```sh
python3 - "$cycle" <<'PY'
import csv
import json
import sys
from pathlib import Path

cycle = Path(sys.argv[1])
with (cycle / "pairs.csv").open(newline="", encoding="utf-8") as stream:
    pairs = list(csv.DictReader(stream))
scores = {"exact": 0, "casefold": 0}
for pair in pairs:
    left, right = pair["left"], pair["right"]
    expected = pair["expected_match"] == "true"
    scores["exact"] += (left == right) == expected
    scores["casefold"] += (left.casefold() == right.casefold()) == expected
print(scores)
with (cycle / "demo.json").open("x", encoding="utf-8") as stream:
    json.dump({"run_id": "demo", "exit_code": 0, "model_calls": 0, "metrics": scores}, stream)
PY
python3 -m research_rsi.cli log-run "$cycle" --record "$cycle/demo.json"
python3 -m research_rsi.cli report-runs "$cycle"
```

预期精确匹配答对 1 对，忽略大小写后答对 2 对。报告显示 `runs: 1`。对同一记录再次执行 `log-run` 会拒绝重复的 `run_id`。真实运行还应按[运行模板](../templates/run.json)记录命令、时间、成本和产物，并把决定写进 `decision.md`。

## 3. 在副本中演示输入变更

```sh
cp -R "$cycle" "$work/changed"
printf '\n' >> "$work/changed/pairs.csv"
python3 -m research_rsi.cli verify "$work/changed"
```

这一步预期返回退出码 1，并报告 `Frozen input changed: pairs.csv`。原目录仍应通过校验。后续调整协议或输入时，另建一个 cycle，保留原有记录。
