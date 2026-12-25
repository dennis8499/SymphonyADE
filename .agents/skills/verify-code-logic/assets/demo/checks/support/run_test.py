"""Translate the real unittest result for the requested method."""
import json
import sys
import unittest
from test_stock import Warehouse

test = Warehouse(sys.argv[1])
result = unittest.TestResult()
test.run(result)
row = {"name": test.id(), "outcome": "Error"}
if len(result.failures) == 1:
    row.update(outcome="Failed", failure_kind="assertion", message=result.failures[0][1].splitlines()[-1])
elif result.testsRun == 1 and result.wasSuccessful() and not result.skipped:
    row.update(outcome="Passed")
print(json.dumps(row))
sys.exit(0 if row["outcome"] == "Passed" else 1)
