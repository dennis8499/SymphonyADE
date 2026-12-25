import unittest
from stock import receive, update


class Warehouse(unittest.TestCase):
    def test_distinct(self):
        self.assertEqual(receive(5, 3, 1, 2)[1], 2, "wrong count")

    def test_rollback(self):
        self.assertEqual(update(5, 8, True, True), [5, 0], "rollback lost")
