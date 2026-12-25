import json
import sys
import stock

request = json.load(sys.stdin)
fn = {"receive": stock.receive, "update": stock.update}[request["check"]]
print(json.dumps([{"id": case["id"], "actual": fn(*case["args"])} for case in request["cases"]]))
