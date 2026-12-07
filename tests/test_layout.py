"""Tests for statement sizing and R1 source rearrangement."""

import unittest

from sicxe.layout import (
    compute_layout,
    is_movable,
    rearrange,
    rearranged_text,
    statement_size,
)
from sicxe.syntax import parse_source


def source(text):
    return parse_source(text)


def by_label(lines):
    return {line.label: line for line in lines if line.label}


class TestStatementSize(unittest.TestCase):
    def test_sizes(self):
        cases = {
            "        START   1000": (0, None),
            "        END": (0, None),
            "        LTORG": (0, None),
            "        WORD    5": (3, None),
            "        RESW    2": (6, None),
            "        RESB    64": (64, None),
            "        BYTE    C'EOF'": (3, None),
            "        LDA     BUF": (3, None),
            "        +LDA    BUF": (4, None),
            "        &LDA    BUF": (3, None),
            "        ADDK    X,1": (3, None),
            "        FIX": (1, None),
            "        ADDR    A,X": (2, None),
        }
        for text, expected in cases.items():
            line = source(text)[0]
            self.assertEqual(statement_size(line), expected, text)

    def test_bad_reserve_count(self):
        line = source("        RESW    -1")[0]
        self.assertIn("bad operand", statement_size(line)[1])

    def test_unknown_instruction(self):
        line = source("        FLY     A")[0]
        self.assertIn("unknown instruction", statement_size(line)[1])

    def test_prefix_on_small_format(self):
        line = source("        +FIX")[0]
        size, error = statement_size(line)
        self.assertEqual(size, 1)
        self.assertIn("prefix", error)


class TestComputeLayout(unittest.TestCase):
    def test_addresses_and_length(self):
        text = (
            "SAMPLE  START   1000\n"
            "        LDA     A\n"
            "        STA     A\n"
            "A       RESW    1\n"
            "        END     SAMPLE\n"
        )
        layout = compute_layout(source(text))
        self.assertEqual(layout.program_name, "SAMPLE")
        self.assertEqual(layout.start, 0x1000)
        self.assertEqual(layout.symbols["A"], 0x1006)
        self.assertEqual(layout.length, 0x9)
        self.assertEqual(layout.line_addresses[2], 0x1000)
        self.assertEqual(layout.line_addresses[3], 0x1003)

    def test_literal_pool_placement(self):
        text = (
            "LIT     START   1000\n"
            "        LDA     =C'EOF'\n"
            "        LTORG\n"
            "        LDA     =X'F1'\n"
            "        END     LIT\n"
        )
        layout = compute_layout(source(text))
        self.assertEqual(layout.literals["=C'EOF'"], 0x1003)
        self.assertEqual(layout.literals["=X'F1'"], 0x1009)
        self.assertEqual(layout.length, 0xA)

    def test_indexed_literal_pool_size(self):
        text = (
            "LIT     START   1000\n"
            "        LDA     =C'OK',X\n"
            "        END     LIT\n"
        )
        layout = compute_layout(source(text))
        self.assertEqual(layout.literals["=C'OK'"], 0x1003)
        self.assertEqual(layout.length, 0x5)

    def test_errors(self):
        layout = compute_layout(source("        RSUB\n"))
        self.assertTrue(any("must be START" in message for _, message in layout.errors))

    def test_missing_end(self):
        layout = compute_layout(source("SAMPLE  START   1000\n        RSUB\n"))
        self.assertTrue(any("missing END" in message for _, message in layout.errors))


class TestMovable(unittest.TestCase):
    def test_movable_definitions(self):
        for text in (
            "A       RESW    1",
            "A       RESB    4",
            "A       BYTE    C'X'",
            "A       WORD    12",
            "A       WORD    -3",
        ):
            self.assertTrue(is_movable(source(text)[0]), text)

    def test_non_movable_definitions(self):
        for text in (
            "        RESW    1",
            "A       WORD    B",
            "A       RSUB",
            "A       LDA     B",
        ):
            self.assertFalse(is_movable(source(text)[0]), text)


class TestRearrange(unittest.TestCase):
    def test_moves_variable_after_start(self):
        text = (
            "SAMPLE  START   1000\n"
            "FIRST   LDA     TOTAL\n"
            "        STA     TOTAL\n"
            "        RSUB\n"
            "TOTAL   RESW    1\n"
            "        END     FIRST\n"
        )
        result = rearrange(source(text))
        labels = [line.label for line in result.lines]
        self.assertEqual(labels[:2], ["SAMPLE", "TOTAL"])
        self.assertEqual(result.lines[-1].op, "END")
        decisions = {decision.label: decision for decision in result.decisions}
        self.assertTrue(decisions["TOTAL"].moved)

    def test_end_is_always_last_and_start_first(self):
        text = (
            "SAMPLE  START   1000\n"
            "        END     SAMPLE\n"
            "A       RESW    1\n"
        )
        result = rearrange(source(text))
        self.assertEqual(result.lines[0].op, "START")
        self.assertEqual(result.lines[-1].op, "END")
        self.assertTrue(by_label(result.lines)["A"] is result.lines[1])

    def test_blocks_move_that_would_break_pc_relative_range(self):
        text = (
            "SAMPLE  START   1000\n"
            "        RESB    3000\n"
            "TOTAL   RESB    1\n"
            "        LDA     TOTAL\n"
            "        END     SAMPLE\n"
        )
        result = rearrange(source(text))
        decision = next(item for item in result.decisions if item.label == "TOTAL")
        self.assertFalse(decision.moved)
        self.assertIn("out of range", decision.reason)
        self.assertIn("TOTAL", decision.reason)

    def test_word_with_label_operand_stays(self):
        text = (
            "SAMPLE  START   1000\n"
            "TABLE   WORD    OTHER\n"
            "OTHER   WORD    5\n"
            "        END     SAMPLE\n"
        )
        result = rearrange(source(text))
        decision = next(item for item in result.decisions if item.label == "TABLE")
        self.assertFalse(decision.moved)
        self.assertIn("label", decision.reason)

    def test_word_with_negative_decimal_is_moved(self):
        text = (
            "SAMPLE  START   1000\n"
            "FIRST   LDA     TOTAL\n"
            "        RSUB\n"
            "TOTAL   WORD    -3\n"
            "        END     FIRST\n"
        )
        result = rearrange(source(text))
        decision = next(item for item in result.decisions if item.label == "TOTAL")
        self.assertTrue(decision.moved)

    def test_non_decimal_word_explains_why_it_stays(self):
        text = (
            "SAMPLE  START   1000\n"
            "TABLE   WORD    =X'01'\n"
            "        END     SAMPLE\n"
        )
        result = rearrange(source(text))
        decision = next(item for item in result.decisions if item.label == "TABLE")
        self.assertFalse(decision.moved)
        self.assertIn("decimal constant", decision.reason)

    def test_numeric_format3_reference_blocks_move(self):
        text = (
            "SAMPLE  START   0\n"
            "        LDA     0\n"
            "BIG     RESB    3000\n"
            "        END     SAMPLE\n"
        )
        result = rearrange(source(text))
        decision = next(item for item in result.decisions if item.label == "BIG")
        self.assertFalse(decision.moved)
        self.assertIn("absolute address", decision.reason)

    def test_program_without_variables_keeps_order(self):
        text = (
            "SAMPLE  START   1000\n"
            "        LDA     #5\n"
            "        RSUB\n"
            "        END     SAMPLE\n"
        )
        result = rearrange(source(text))
        self.assertEqual(result.decisions, [])
        self.assertEqual([line.number for line in result.lines], [1, 2, 3, 4])
        self.assertEqual(rearranged_text(result.lines), text)

    def test_rearranged_text_ends_with_newline(self):
        text = "SAMPLE  START   1000\n        RSUB\n        END     SAMPLE\n"
        result = rearrange(source(text))
        output = rearranged_text(result.lines)
        self.assertTrue(output.endswith("\n"))
        self.assertEqual(output.count("START"), 1)

    def test_empty_program(self):
        result = rearrange([])
        self.assertEqual(result.lines, [])
        self.assertEqual(result.decisions, [])


if __name__ == "__main__":
    unittest.main()
