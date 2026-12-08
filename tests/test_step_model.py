"""Tests for the Tkinter-free logic behind the step-by-step viewer."""

from __future__ import annotations

import unittest

from sicxe import assemble_text
from GUI.step_model import (
    classify_records,
    explain_step,
    group_bytes,
    instruction_format,
)

PROGRAM = """\
PROG    START   000000
        LDA     LATER
HERE    RSUB
LATER   RSUB
        END     HERE
"""


class RecordClassificationTests(unittest.TestCase):
    def test_open_t_record_is_flagged(self):
        records = classify_records(
            None,
            ["HPROG  00000000000A", "T0000000301F00000  (open)"],
            0,
        )
        self.assertTrue(records[1].is_open)
        self.assertEqual(records[1].status, "open")

    def test_record_beyond_previous_closed_is_new(self):
        previous = ["HPROG  00000000000A", "T0000000301F00000"]
        current = [
            "HPROG  00000000000A",
            "T0000000301F00000",
            "T000005030000001",
        ]
        records = classify_records(previous, current, 0x05)
        self.assertEqual([r.status for r in records], ["old", "old", "new"])

    def test_record_starting_before_line_is_a_correction(self):
        previous = ["HPROG  00000000000A", "T0000000301F00000"]
        current = [
            "HPROG  00000000000A",
            "T0000000301F00000",
            "T0000000300F00005",
        ]
        records = classify_records(previous, current, 0x10)
        self.assertEqual(records[-1].status, "correction")

    def test_growing_open_record_is_not_a_correction(self):
        previous = ["HPROG  00000000000A", "T0000000601F000002  (open)"]
        current = ["HPROG  00000000000A", "T0000000601F0000020F"]
        records = classify_records(previous, current, 0x08)
        self.assertEqual(records[-1].status, "new")


class FormatDescriptionTests(unittest.TestCase):
    def test_formats(self):
        self.assertIn("Format 3", instruction_format("LDA"))
        self.assertIn("Format 4", instruction_format("+LDA"))
        self.assertIn("Format 6", instruction_format("&LDA"))
        self.assertEqual(instruction_format("LTORG"), "Directive")
        self.assertEqual(instruction_format("BOGUS"), "Unknown")

    def test_group_bytes(self):
        self.assertEqual(group_bytes("001A2B"), "00 1A 2B")
        self.assertEqual(group_bytes(""), "")


class ExplanationTests(unittest.TestCase):
    def setUp(self):
        self.report = assemble_text(PROGRAM, "PROG")
        self.by_line = {snap.line_number: snap for snap in self.report.snapshots}

    def _explain(self, line_number):
        index = next(
            i for i, snap in enumerate(self.report.snapshots)
            if snap.line_number == line_number
        )
        current = self.report.snapshots[index]
        previous = self.report.snapshots[index - 1] if index else None
        records = classify_records(
            previous.records if previous else None,
            current.records,
            current.locctr,
        )
        return explain_step(previous, current, records)

    def test_forward_reference_is_explained(self):
        events = self._explain(2).events
        text = " ".join(event.text for event in events)
        self.assertIn("forward reference", text)
        self.assertTrue(any(event.kind == "forward" for event in events))

    def test_later_definition_writes_corrections(self):
        events = self._explain(4).events
        text = " ".join(event.text for event in events)
        self.assertIn("is now defined", text)
        self.assertIn("correction", text.lower())

    def test_every_snapshot_explains_something(self):
        for snap in self.report.snapshots:
            events = self._explain(snap.line_number).events
            self.assertTrue(events, f"line {snap.line_number} has no explanation")


if __name__ == "__main__":
    unittest.main()
