"""Replay reviewed CASEs through the real handler and probe the SQLite constraints directly."""
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import sqlite3
import unittest

from member import update_profile

CASES = json.loads(Path("../scenarios.json").read_text("utf8"))["scenarios"]
READINGS = []


def record(test, channel, value):
    READINGS.append(dict(test=test.id(), channel=channel, observed=value))


def tearDownModule():
    if path := os.getenv("HARNESS_RUNTIME"):
        Path(path).write_text(json.dumps(READINGS), encoding="utf8")


class Form(HTMLParser):
    def __init__(self):
        super().__init__()
        self.controls = []

    def handle_starttag(self, tag, attrs):
        self.controls.append((tag, dict(attrs)))


class Product(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(Path("schema.sql").read_text("utf8"))

    def names(self):
        return dict(self.db.execute("SELECT id, display_name FROM members"))

    def test_rollback(self):
        original = self.names()
        # FAIL (unlike ABORT) preserves the modification until the transaction rolls back.
        self.db.executescript("""CREATE TEMP TRIGGER fail_write AFTER UPDATE ON members
            BEGIN SELECT RAISE(FAIL, 'after write'); END;""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "after write"):
            update_profile(self.db, 1, {"displayName": "小林"})
        self.assertEqual((self.names(), self.db.in_transaction), (original, False), "rollback failed")

    def test_form(self):
        page = Form()
        page.feed(Path("profile.html").read_text("utf8"))
        controls = dict(page.controls)
        record(self, "表單 HTML 字數上限", int(controls["input"]["maxlength"]))
        self.assertEqual(controls["form"]["method"].lower(), "post")
        self.assertEqual(controls["form"]["action"], "/me/profile")
        self.assertEqual(controls["input"]["name"], "displayName")
        self.assertEqual(controls["input"].get("type", "text"), "text")
        self.assertNotIn("disabled", controls["input"])
        self.assertNotIn("readonly", controls["input"])
        self.assertIn("required", controls["input"])
        self.assertEqual(controls["input"]["maxlength"], "100")
        self.assertIn("button", controls)
        self.assertEqual(controls["button"].get("type", "submit"), "submit")
        self.assertNotIn("disabled", controls["button"])


def handler_case(case):
    def test(self):
        member, value = case["args"]
        form = {} if value == -1 else {"displayName": value}
        expected = self.names()
        self.assertEqual(expected, {1:"小明", 2:"小美"})
        before = self.db.total_changes
        code, body = update_profile(self.db, member or None, form)
        if case["id"] == "CASE-04":
            record(self, "API 狀態", code)
            record(self, "API 回傳字數", len(body))
            record(self, "SQLite 回讀與輸入完全相同", self.names()[member] == value)
        if case["id"] == "CASE-15":
            record(self, "API 狀態", code)
            record(self, "錯誤訊息", body)
            record(self, "SQLite 寫入次數", self.db.total_changes - before)
            record(self, "兩筆原值均未變更", self.names() == expected)
        self.assertFalse(self.db.in_transaction, "commit missing")
        status, count, target, length = case["expect"]
        self.assertEqual((code, self.db.total_changes - before), (status, count), "wrong status or writes")
        if status == 200:
            self.assertEqual((target, length), (member, len(value)))
            expected[target] = value
            self.assertEqual(body, value, "name truncated")
        else:
            self.assertEqual(body, {403:"FORBIDDEN", 422:"INVALID_NAME"}[status])
        self.assertEqual(self.names(), expected, "wrong member")
    return test


def column_case(case):
    def test(self):
        _, value = case["args"]
        column = next(r for r in self.db.execute("PRAGMA table_info(members)") if r[1] == "display_name")
        self.assertEqual(column[2:4], ("VARCHAR(100)", 1), "wrong column")
        original = self.names()
        command = "UPDATE members SET display_name = ? WHERE id = 2"
        if case["expect"][0] == 200:
            self.db.execute(command, (value,))
            original[2] = value
        else:
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(command, (value,))
        self.assertEqual(self.names(), original)
    return test


for case in CASES:
    if case["ac"] != "AC-1":
        continue
    setattr(Product, "test_api_" + case["id"], handler_case(case))
    member, value = case["args"]
    if member and (isinstance(value,str) or value is None):
        setattr(Product, "test_sql_" + case["id"], column_case(case))
