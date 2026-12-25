"""Deliberately weak check. Only the non-member branch is asserted."""
import unittest
from order import discount


class Order(unittest.TestCase):
    def test_non_member(self):
        self.assertEqual(discount(100, False), 100)
