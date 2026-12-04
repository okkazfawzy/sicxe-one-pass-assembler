"""Tests for SYMTAB / LITTAB and pending-reference lists (R2/R4/R5)."""

import unittest

from sicxe.syntax import parse_line
from sicxe.tables import (
    LiteralTable,
    PendingList,
    SymbolTable,
    drain_literal_references,
)


def line(number=1, text="        LDA     TARGET"):
    parsed = parse_line(number, text)
    assert parsed is not None
    return parsed


class TestPendingList(unittest.TestCase):
    def test_fifo_order_and_size(self):
        pending = PendingList()
        first = line(2)
        second = line(4)
        pending.add(0x1000, first)
        pending.add(0x1003, second)
        self.assertEqual(len(pending), 2)
        self.assertTrue(pending)
        self.assertEqual([ref.address for ref in pending], [0x1000, 0x1003])
        self.assertEqual([ref.line.number for ref in pending], [2, 4])

    def test_first_and_drain(self):
        pending = PendingList()
        pending.add(0x1000, line(2))
        pending.add(0x1003, line(4))
        self.assertEqual(pending.first().address, 0x1000)
        drained = pending.drain()
        self.assertEqual([ref.address for ref in drained], [0x1000, 0x1003])
        self.assertEqual(len(pending), 0)
        self.assertFalse(pending)
        self.assertIsNone(pending.first())

    def test_equality_with_list(self):
        pending = PendingList()
        pending.add(0x1000, line())
        self.assertEqual(pending, list(pending))


class TestSymbolTable(unittest.TestCase):
    def test_forward_reference_then_definition(self):
        table = SymbolTable()
        self.assertIsNone(table.reference("BUF", 0x1000, line(2)))
        record = table.get("BUF")
        self.assertIsNotNone(record)
        self.assertFalse(record.defined)
        self.assertEqual(len(record.pending), 1)

        duplicate, references = table.declare("BUF", 0x1010)
        self.assertFalse(duplicate)
        self.assertEqual([ref.address for ref in references], [0x1000])
        self.assertTrue(record.defined)
        self.assertEqual(record.address, 0x1010)
        self.assertEqual(table.reference("BUF", 0x2000, line(3)), 0x1010)

    def test_definition_seen_before_use(self):
        table = SymbolTable()
        table.declare("BUF", 0x1010)
        self.assertEqual(table.reference("BUF", 0x1000, line()), 0x1010)
        self.assertEqual(len(table.get("BUF").pending), 0)

    def test_duplicate_definition(self):
        table = SymbolTable()
        table.declare("BUF", 0x1010)
        duplicate, references = table.declare("BUF", 0x1020)
        self.assertTrue(duplicate)
        self.assertEqual(references, [])
        self.assertEqual(table.get("BUF").address, 0x1010)

    def test_records_and_undefined(self):
        table = SymbolTable()
        table.reference("LATER", 0x1000, line(2))
        table.declare("HERE", 0x1010)
        self.assertEqual([record.name for record in table.records()], ["LATER", "HERE"])
        self.assertEqual([record.name for record in table.undefined()], ["LATER"])
        self.assertEqual(table.get("LATER").status(), "undefined")
        self.assertEqual(table.get("HERE").status(), "defined")

    def test_first_appearance_order_is_stable(self):
        table = SymbolTable()
        table.declare("Z", 1)
        table.reference("A", 2, line())
        table.declare("M", 3)
        self.assertEqual([record.name for record in table.records()], ["Z", "A", "M"])


class TestLiteralTable(unittest.TestCase):
    def test_deduplicates_equal_literals(self):
        table = LiteralTable()
        self.assertEqual(table.use("=C'EOF'", 0x1000, line(2)), (None, None))
        self.assertEqual(table.use("=C'EOF'", 0x1003, line(3)), (None, None))
        records = table.records()
        self.assertEqual(len(records), 1)
        self.assertEqual(len(records[0].pending), 2)

    def test_place_assigns_addresses_and_advances_locctr(self):
        table = LiteralTable()
        table.use("=C'EOF'", 0x1000, line(2))
        table.use("=X'F1'", 0x1003, line(3))
        placed, locctr = table.place(0x1010)
        self.assertEqual([record.text for record in placed], ["=C'EOF'", "=X'F1'"])
        self.assertEqual([record.address for record in placed], [0x1010, 0x1013])
        self.assertEqual(locctr, 0x1014)
        self.assertTrue(all(record.placed for record in placed))

    def test_use_after_placement_returns_address(self):
        table = LiteralTable()
        table.use("=C'EOF'", 0x1000, line(2))
        table.place(0x1010)
        record = table.get("=C'EOF'")
        before = len(record.pending)
        self.assertEqual(table.use("=C'EOF'", 0x1003, line(3)), (0x1010, None))
        self.assertEqual(len(record.pending), before)

    def test_bad_literal_reports_error(self):
        table = LiteralTable()
        address, error = table.use("=C''", 0x1000, line(2))
        self.assertIsNone(address)
        self.assertIn("empty constant", error)
        self.assertEqual(table.get("=C''").status(), "bad")

    def test_drain_references(self):
        table = LiteralTable()
        table.use("=C'EOF'", 0x1000, line(2))
        table.use("=C'EOF'", 0x1003, line(3))
        record = table.get("=C'EOF'")
        self.assertEqual(record.status(), "waiting")
        references = drain_literal_references(record)
        self.assertEqual([ref.address for ref in references], [0x1000, 0x1003])
        self.assertEqual(len(record.pending), 0)

    def test_record_data_and_status(self):
        table = LiteralTable()
        table.use("=X'F1'", 0x1000, line())
        record = table.get("=X'F1'")
        self.assertEqual(record.length, 1)
        self.assertEqual(record.data(), b"\xF1")
        self.assertEqual(record.status(), "waiting")


if __name__ == "__main__":
    unittest.main()
