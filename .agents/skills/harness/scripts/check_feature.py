"""Parse and compile a generated feature without loading the target project's code."""
import json
import sys

from gherkin.parser import Parser
from gherkin.pickles.compiler import Compiler


def check(feature, data):
    document = Parser().parse(feature)
    items = Compiler().compile(dict(document, uri="scenarios.feature"))
    for scenario, case in zip(items, data["scenarios"], strict=True):
        if scenario["name"] != case["id"] + "　" + " ".join(case["title"].splitlines()).strip():
            raise ValueError(f"{case['id']} Gherkin 標題不符")
        tags = [t["name"] for t in scenario["tags"]]
        names = [*case["terms"], *case["req"], case["ac"], *case["claims"], *case["rules"], *case["probes"], *case["decisions"], case["id"]]
        if "manual" in case:
            names.append("manual")
        if case["pending"]:
            names.append("pending")
        if tags != ["@" + name for name in names]:
            raise ValueError(f"{case['id']} Gherkin 標籤錯誤")
        steps = [s["text"] for s in scenario["steps"]]
        expected = []
        for key, prefix in (("given", ""), ("args", "輸入 JSON "), ("before", "舊版觀測 JSON "),
                            ("when", ""), ("then", ""), ("expect", "預期 JSON ")):
            if key in case:
                expected.append(prefix + json.dumps(case[key], ensure_ascii=False, separators=(",", ":"))
                                if prefix else " ".join(case[key].splitlines()).strip())
        if steps != expected:
            raise ValueError(f"{case['id']} Gherkin 步驟與交接資料不符")


if __name__ == "__main__":
    check(**json.load(sys.stdin))
