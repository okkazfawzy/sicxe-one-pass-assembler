"""Tests for source-field parsing in :mod:`sicxe.syntax`."""

import unittest

from sicxe.syntax import parse_line, parse_source, read_field, source_text


class TestParseLine(unittest.TestCase):
    def test_label_instruction_operand(self):
        line = parse_line(1, "LABEL   START   1000")
        self.assertEqual(line.label, "LABEL")
        self.assertEqual(line.op, "START")
        self.assertEqual(line.arg, "1000")
        self.assertIsNone(line.remark)
        self.assertEqual(line.number, 1)

    def test_no_label(self):
        line = parse_line(7, "        LDA     BUF")
        self.assertIsNone(line.label)
        self.assertEqual(line.op, "LDA")
        self.assertEqual(line.arg, "BUF")

    def test_mnemonic_is_uppercased(self):
        self.assertEqual(parse_line(1, "        lda     buf").op, "LDA")

    def test_trailing_comment(self):
        line = parse_line(1, "        LDA     BUF     LOAD THE BUFFER")
        self.assertEqual(line.arg, "BUF")
        self.assertEqual(line.remark, "LOAD THE BUFFER")

    def test_quoted_constant_keeps_spaces(self):
        line = parse_line(1, "        BYTE    C'HELLO WORLD'")
        self.assertEqual(line.arg, "C'HELLO WORLD'")

    def test_register_pair_with_space(self):
        self.assertEqual(parse_line(1, "        ADDR    A, X").arg, "A,X")

    def test_no_operand_instruction(self):
        line = parse_line(1, "        RSUB")
        self.assertIsNone(line.arg)

    def test_no_operand_instruction_ignores_text(self):
        line = parse_line(1, "        RSUB    SOMETHING")
        self.assertIsNone(line.arg)
        self.assertEqual(line.remark, "SOMETHING")

    def test_blank_and_comment_lines(self):
        for raw in ("", "   ", "\t", ". just a comment", "   . indented comment"):
            self.assertIsNone(parse_line(3, raw), repr(raw))

    def test_crlf_is_stripped(self):
        line = parse_line(1, "START  1000\r\n")
        self.assertEqual(line.raw, "START  1000")

    def test_statement_rendering(self):
        line = parse_line(1, "LABEL   LDA     BUF,X")
        self.assertEqual(line.statement(), "LABEL    LDA      BUF,X")


class TestReadField(unittest.TestCase):
    def test_skips_leading_whitespace(self):
        field, cursor = read_field("   hello world", 0)
        self.assertEqual(field, "hello")
        self.assertEqual(cursor, 8)

    def test_respects_quotes(self):
        text = "BYTE C'A B' next"
        field, cursor = read_field(text, 0)
        self.assertEqual(field, "BYTE")
        field, cursor = read_field(text, cursor)
        self.assertEqual(field, "C'A B'")
        field, _ = read_field(text, cursor)
        self.assertEqual(field, "next")


class TestParseSource(unittest.TestCase):
    def test_skips_blank_and_comment_lines_but_keeps_numbers(self):
        text = "START   1000\n\n. comment\n        RSUB\n        END\n"
        lines = parse_source(text)
        self.assertEqual([line.number for line in lines], [1, 4, 5])
        self.assertEqual([line.op for line in lines], ["START", "RSUB", "END"])

    def test_source_text_round_trips_statements(self):
        text = "START   1000\n        RSUB\n        END\n"
        self.assertEqual(source_text(parse_source(text)), text)

    def test_source_text_of_empty_list(self):
        self.assertEqual(source_text([]), "")


if __name__ == "__main__":
    unittest.main()
