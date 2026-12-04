"""Tests for memory-operand decoding in :mod:`sicxe.operands`."""

import unittest

from sicxe.operands import decode


class TestDecode(unittest.TestCase):
    def test_simple_symbol(self):
        operand, error = decode("BUF")
        self.assertIsNone(error)
        self.assertEqual(operand.mode, "simple")
        self.assertFalse(operand.indexed)
        self.assertEqual(operand.kind, "symbol")
        self.assertEqual(operand.name, "BUF")

    def test_simple_number(self):
        operand, error = decode("1234")
        self.assertIsNone(error)
        self.assertEqual(operand.kind, "number")
        self.assertEqual(operand.number, 1234)

    def test_immediate(self):
        operand, error = decode("#5")
        self.assertIsNone(error)
        self.assertEqual(operand.mode, "immediate")
        self.assertEqual(operand.number, 5)

    def test_negative_immediate(self):
        self.assertEqual(decode("#-5")[0].number, -5)

    def test_indirect(self):
        operand, error = decode("@PTR")
        self.assertIsNone(error)
        self.assertEqual(operand.mode, "indirect")
        self.assertEqual(operand.name, "PTR")

    def test_indexed(self):
        operand, error = decode("BUF,X")
        self.assertIsNone(error)
        self.assertTrue(operand.indexed)
        self.assertEqual(operand.name, "BUF")

    def test_literal(self):
        operand, error = decode("=C'EOF'")
        self.assertIsNone(error)
        self.assertEqual(operand.kind, "literal")
        self.assertEqual(operand.name, "=C'EOF'")

    def test_literal_is_not_allowed_with_prefix_mode(self):
        for text in ("#=C'EOF'", "@=C'EOF'"):
            operand, error = decode(text)
            self.assertIsNone(operand)
            self.assertIn("literal", error)

    def test_indexing_cannot_combine_with_hash_or_at(self):
        for text in ("#BUF,X", "@BUF,X"):
            operand, error = decode(text)
            self.assertIsNone(operand)
            self.assertIn("indexing", error)

    def test_missing_operand(self):
        for text in (None, "", "#", "@"):
            operand, error = decode(text)
            self.assertIsNone(operand)
            self.assertIn("missing operand", error)

    def test_bad_operand(self):
        operand, error = decode("A-B")
        self.assertIsNone(operand)
        self.assertIn("bad operand", error)

    def test_underscore_names_are_symbols(self):
        self.assertEqual(decode("_TMP")[0].name, "_TMP")


if __name__ == "__main__":
    unittest.main()
