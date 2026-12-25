"""Regression cases for explicit implementation instructions and their sources."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from intake import collect, implementation_instruction


REQUEST = "請幫我使用 @skills/harness/ 修正開工指示無法辨識技能路徑的問題並完成驗收"
PREFIX = "請幫我使用 @skills/harness/ "


class StartInstruction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readings = []

    @classmethod
    def tearDownClass(cls):
        if path := os.environ.get("HARNESS_RUNTIME"):
            Path(path).write_text(json.dumps(cls.readings, ensure_ascii=False), encoding="utf8")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()

    def request(self, message, files=()):
        data = collect(self.work, message, files)
        (self.work / "request.json").write_text(json.dumps(data), encoding="utf8")

    def recognized(self, quote, *, source="reply"):
        try:
            result = implementation_instruction(self.work, source, quote if source == "reply" else None)
        except ValueError as error:
            self.assertIn("缺少明確實作指示", str(error))
            accepted = False
        else:
            self.assertEqual(result, quote)
            accepted = True
        self.readings.append(dict(test=self.id(), channel="回傳完整指示", observed=accepted))
        return accepted

    def test_case_01(self):
        self.request(REQUEST)
        actual = self.recognized(REQUEST, source="request")
        self.assertIs(actual, True, "instruction 01 mismatch")
        with self.assertRaisesRegex(ValueError, "原始指示"):
            implementation_instruction(self.work, "request", "請實作別的功能")

    def test_case_02(self):
        actual = self.recognized(PREFIX + "根據這份計畫書進行實作並完成驗收")
        self.assertIs(actual, True, "instruction 02 mismatch")

    def test_case_03(self):
        actual = self.recognized(PREFIX + "針對這兩項改善建議進行實作並完成驗收")
        self.assertIs(actual, True, "instruction 03 mismatch")

    def test_case_04(self):
        actual = self.recognized("請幫我修正開工指示無法辨識技能路徑的問題並完成驗收")
        self.assertIs(actual, True, "instruction 04 mismatch")
        for quote in ("$harness 請實作", "請依這版計畫實作", "請把問題修好", "please fix the parser"):
            self.assertEqual(implementation_instruction(self.work, "reply", quote), quote)

    def test_case_05(self):
        actual = self.recognized(PREFIX + "根據文章的內容產生計畫書")
        self.assertIs(actual, False, "instruction 05 mismatch")
        for text in ("", "修正這份計畫", "實作計畫書", "針對實作問題進行分析", "只要規劃，請勿實作"):
            with self.assertRaisesRegex(ValueError, "缺少明確實作指示", msg=text):
                implementation_instruction(self.work, "reply", PREFIX + text)

    def test_case_06(self):
        actual = self.recognized(PREFIX + "實作這份計畫，等我確認")
        self.assertIs(actual, False, "instruction 06 mismatch")

    def test_case_07(self):
        actual = self.recognized(PREFIX + "實作這份計畫嗎？")
        self.assertIs(actual, False, "instruction 07 mismatch")

    def test_case_08(self):
        file = self.work / "attachment.text"
        file.write_text(REQUEST, encoding="utf8")
        self.request("", [file])
        actual = self.recognized(REQUEST, source="request")
        self.assertIs(actual, False, "instruction 08 mismatch")
        self.request("只做規劃", [file])
        with self.assertRaisesRegex(ValueError, "缺少明確實作指示"):
            implementation_instruction(self.work, "request", None)

    def test_case_09(self):
        actual = self.recognized("請幫我使用 @skills/harness-old/ 修正問題")
        self.assertIs(actual, False, "instruction 09 mismatch")
        for path in ("@skills/other/", "@skills/harness/scripts/", "@skills/harness.py", "@skills/harness2"):
            with self.assertRaisesRegex(ValueError, "缺少明確實作指示", msg=path):
                implementation_instruction(self.work, "reply", f"請使用 {path} 實作")

    def test_case_10(self):
        actual = self.recognized(PREFIX + "根據這份計畫書進行實作前的風險評估")
        self.assertIs(actual, False, "instruction 10 mismatch")
        for text in ("針對這份規格進行實作可行性分析", "針對「尚未進行實作」的文字進行說明",
                     "針對這兩項改善建議進行實作之前的評估"):
            with self.assertRaisesRegex(ValueError, "缺少明確實作指示", msg=text):
                implementation_instruction(self.work, "reply", PREFIX + text)

    def test_case_11(self):
        actual = self.recognized("請使用 @skills/harness/ 實作這份計畫，先不開工")
        self.assertIs(actual, False, "instruction 11 mismatch")
        with self.assertRaisesRegex(ValueError, "缺少明確實作指示"):
            implementation_instruction(self.work, "reply", PREFIX + "實作這份計畫，暫緩開工")

    def test_case_12(self):
        actual = self.recognized(PREFIX + "根據計畫書實作")
        self.assertIs(actual, True, "instruction 12 mismatch")
        for quote in ("請使用 @skills/harness 實作", "請使用 @skills/harness/，請修正問題",
                      "@skills/harness/ 請實作", "請使用 @skills\\harness\\ 修復問題"):
            self.assertEqual(implementation_instruction(self.work, "reply", quote), quote)

    def test_case_13(self):
        actual = self.recognized(PREFIX + "修正前端問題並完成驗收")
        self.assertIs(actual, True, "instruction 13 mismatch")
        quote = "請先幫我使用 @skills/harness/ 實作前四項優化，並補上回歸測試"
        self.assertEqual(implementation_instruction(self.work, "reply", quote), quote)

    def test_case_14(self):
        actual = self.recognized("請使用 @skills/harness/ 實作這份計畫前，先評估風險")
        self.assertIs(actual, False, "instruction 14 mismatch")

    def test_case_15(self):
        actual = self.recognized(PREFIX + "根據這份計畫書進行實作前風險評估")
        self.assertIs(actual, False, "instruction 15 mismatch")
        for text in ("實作這份計畫前，請評估風險", "實作前進行風險評估", "實作這份計畫前做可行性分析"):
            with self.assertRaisesRegex(ValueError, "缺少明確實作指示", msg=text):
                implementation_instruction(self.work, "reply", PREFIX + text)

    def test_case_16(self):
        actual = self.recognized(PREFIX + "針對「根據這份計畫書進行實作」的文字進行說明")
        self.assertIs(actual, False, "instruction 16 mismatch")
        for left, right in ("『』", '""', "“”", "‘’", "（）"):
            text = f"針對{left}根據這份計畫書進行實作{right}的文字進行說明"
            with self.assertRaisesRegex(ValueError, "缺少明確實作指示", msg=text):
                implementation_instruction(self.work, "reply", PREFIX + text)


if __name__ == "__main__":
    unittest.main()
