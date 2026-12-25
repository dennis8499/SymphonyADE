"""Observe the existing UI, API and SQLite limit before changing any product files."""
from pathlib import Path
import sqlite3
import unittest
from member import update_profile


class Profile(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(Path("schema.sql").read_text("utf8"))

    def test_form(self):
        page = Path("profile.html").read_text("utf8")
        self.assertIn('name="displayName" required maxlength="50"', page)

    def test_api(self):
        self.assertEqual(update_profile(self.db, 1, {"displayName":"李"*50}), (200, "李"*50))
        self.assertEqual(update_profile(self.db, 1, {"displayName":"李"*51}), (422, "INVALID_NAME"))
        self.assertEqual(self.db.execute("SELECT display_name FROM members WHERE id = 1").fetchone(), ("李"*50,))

    def test_constraint(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE members SET display_name = ?", ("李"*51,))
