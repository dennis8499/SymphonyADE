import json
import os
from pathlib import Path
import unittest
from stock import receive

READINGS = []


def tearDownModule():
    if path := os.getenv("HARNESS_RUNTIME"):
        Path(path).write_text(json.dumps(READINGS), encoding="utf8")


class Receiving(unittest.TestCase):
    def submit(self, first, second):
        result = receive(5, 3, first, second)
        for channel, value in (("首次交易編號", first), ("第二次交易編號", second),
                               ("入庫次數", result[1]), ("庫存結餘", result[0])):
            READINGS.append(dict(test=self.id(), channel=channel, observed=value))
        return result

    def test_duplicate(self):
        self.assertEqual(self.submit(1, 1), [8, 1], "duplicate applied")

    def test_distinct(self):
        self.assertEqual(self.submit(1, 2), [11, 2], "different receipt lost")
