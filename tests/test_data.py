"""Tests for the numeric / constant helpers in :mod:`sicxe.data`."""

import unittest

from sicxe.data import (
    constant_bytes,
    constant_size,
    fits_unsigned,
    literal_bytes,
    literal_size,
    parse_decimal,
    parse_hex,
    split_constant,
)


class TestParseDecimal(unittest.TestCase):
    def test_positive(self):
        self.assertEqual(parse_decimal("42"), 42)

    def test_signed(self):
        self.assertEqual(parse_decimal("-3"), -3)
        self.assertEqual(parse_decimal("+7"), 7)

    def test_zero(self):
        self.assertEqual(parse_decimal("0"), 0)

    def test_rejects_non_decimal(self):
        for text in ("", None, "0x10", "1 2", "12a", " 1"):
            self.assertIsNone(parse_decimal(text), text)


class TestParseHex(unittest.TestCase):
    def test_values(self):
        self.assertEqual(parse_hex("1A"), 0x1A)
        self.assertEqual(parse_hex("ffff"), 0xFFFF)
        self.assertEqual(parse_hex("0"), 0)

    def test_rejects_bad_hex(self):
        for text in ("", None, "GG", "12G", "-1"):
            self.assertIsNone(parse_hex(text), text)


class TestSplitConstant(unittest.TestCase):
    def test_character(self):
        self.assertEqual(split_constant("C'EOF'"), ("C", "EOF"))
        self.assertEqual(split_constant("c'abc'"), ("C", "abc"))

    def test_hex(self):
        self.assertEqual(split_constant("X'F1'"), ("X", "F1"))
        self.assertEqual(split_constant("x'f1'"), ("X", "f1"))

    def test_rejects(self):
        for text in ("C'EOF", "Z'1'", "C 1", "", None):
            self.assertIsNone(split_constant(text), text)


class TestConstantSize(unittest.TestCase):
    def test_character_size(self):
        self.assertEqual(constant_size("C'EOF'"), (3, None))
        self.assertEqual(constant_size("C'HELLO'"), (5, None))

    def test_hex_size(self):
        self.assertEqual(constant_size("X'F1'"), (1, None))
        self.assertEqual(constant_size("X'F1A2'"), (2, None))

    def test_errors(self):
        self.assertEqual(constant_size("C''")[1], "empty constant C''")
        self.assertIn("bad constant", constant_size("Z'1'")[1])
        self.assertIn("odd number", constant_size("X'ABC'")[1])
        self.assertIn("bad hex digit", constant_size("X'GG'")[1])

    def test_non_ascii_character_constant(self):
        size, error = constant_size("C'\u00e9'")
        self.assertEqual(size, 1)
        self.assertIn("ASCII", error)


class TestConstantBytes(unittest.TestCase):
    def test_character_bytes(self):
        self.assertEqual(constant_bytes("C'EOF'"), b"EOF")

    def test_hex_bytes(self):
        self.assertEqual(constant_bytes("X'F1A2'"), bytes.fromhex("F1A2"))

    def test_bad_constant_raises(self):
        with self.assertRaises(ValueError):
            constant_bytes("Z'1'")


class TestLiteralHelpers(unittest.TestCase):
    def test_literal_size(self):
        self.assertEqual(literal_size("=C'EOF'"), (3, None))
        self.assertEqual(literal_size("=X'F1'"), (1, None))

    def test_literal_size_rejects_missing_equals(self):
        self.assertIn("bad literal", literal_size("C'EOF'")[1])

    def test_literal_bytes(self):
        self.assertEqual(literal_bytes("=C'EOF'"), b"EOF")
        self.assertEqual(literal_bytes("=X'F1'"), b"\xF1")

    def test_literal_bytes_rejects_missing_equals(self):
        with self.assertRaises(ValueError):
            literal_bytes("C'EOF'")


class TestFitsUnsigned(unittest.TestCase):
    def test_bounds(self):
        self.assertTrue(fits_unsigned(0, 8))
        self.assertTrue(fits_unsigned(255, 8))
        self.assertFalse(fits_unsigned(256, 8))
        self.assertFalse(fits_unsigned(-1, 8))


if __name__ == "__main__":
    unittest.main()
