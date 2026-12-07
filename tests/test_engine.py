"""End-to-end tests for the one-pass engine.

The official TESTFW program from the assignment PDFs is the main regression
fixture.  Its expected object program is reproduced below and must match the
lecturer's TESTFW_obj.pdf byte for byte -- including the implicit n = i = 1
encoding of RSUB (``4F 00 00``), which is a Format 3 instruction.
"""

import unittest
from pathlib import Path

from sicxe import assemble_path, assemble_text

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL_SOURCE = ROOT / "input" / "TESTFW.txt"

SPEC_OBJECT = """\
HTESTFW000000000028
T000000020004F4B
T0000050303F000002
T0000080701F0100050F100002
T00000F0300F000002
T000012120000C00001B2000332000000000C0B410F81005
T0000120300F0C0024
T00001803000332009
T00001B0303F000024
T000024040004F000001
T000015030001B200F
E000008
"""


def asm(text, hint="PROG"):
    return assemble_text(text, hint)


def program(*statements):
    return assemble_text("\n".join(statements) + "\n")


def memory_image(report):
    """Apply the T records in order, so corrections override dummy zeros."""
    image = {}
    for record in report.t_records:
        for offset, byte in enumerate(record.data):
            image[record.start + offset] = byte
    return image


def bytes_at(image, address, length):
    return bytes(image.get(address + offset, 0) for offset in range(length))


class TestOfficialTestfw(unittest.TestCase):
    def setUp(self):
        self.report = assemble_path(OFFICIAL_SOURCE)

    def test_assembles_without_errors(self):
        self.assertTrue(self.report.ok, [error.render() for error in self.report.errors])
        self.assertEqual(self.report.errors, [])

    def test_header_fields(self):
        self.assertEqual(self.report.program_name, "TESTFW")
        self.assertEqual(self.report.start_address, 0)
        self.assertEqual(self.report.program_length, 0x28)
        self.assertEqual(self.report.entry_point, 0x08)

    def test_object_program(self):
        self.assertEqual(self.report.object_text, SPEC_OBJECT)

    def test_record_count_and_order(self):
        starts = [record.start for record in self.report.t_records]
        self.assertEqual(
            starts,
            [0x00, 0x05, 0x08, 0x0F, 0x12, 0x12, 0x18, 0x1B, 0x24, 0x15],
        )

    def test_masks(self):
        masks = [record.mask for record in self.report.t_records]
        self.assertEqual(masks, [0x000, 0x03F, 0x01F, 0x00F, 0x000, 0x00F, 0x000, 0x03F, 0x000, 0x000])

    def test_rearranged_source_is_stable(self):
        original = OFFICIAL_SOURCE.read_text(encoding="utf-8-sig")
        self.assertEqual(self.report.rearranged_source, original)

    def test_rearrangement_report_lists_every_variable(self):
        decisions = {item.label: item for item in self.report.rearrangement.decisions}
        self.assertEqual(set(decisions), {"MSG", "RESULT", "PTR", "PTR2"})
        self.assertTrue(decisions["MSG"].moved)
        self.assertTrue(decisions["RESULT"].moved)
        self.assertFalse(decisions["PTR"].moved)
        self.assertFalse(decisions["PTR2"].moved)

    def test_trace_has_one_block_per_line(self):
        self.assertEqual(self.report.trace_text.count("\n--- Line "), len(self.report.snapshots))
        self.assertEqual(len(self.report.snapshots), 17)
        self.assertIn("ONE-PASS SIC/XE ASSEMBLER", self.report.trace_text)
        self.assertIn("SOURCE REARRANGEMENT REPORT (R1)", self.report.trace_text)
        self.assertIn("ASSEMBLY TRACE", self.report.trace_text)
        self.assertIn("ERRORS (R8) - none", self.report.trace_text)
        self.assertIn("E000008", self.report.trace_text)
        self.assertIn("HTESTFW000000000028", self.report.trace_text)

    def test_object_matches_the_lecturer_pdf_exactly(self):
        self.assertEqual(self.report.object_text, SPEC_OBJECT)


class TestForwardReferences(unittest.TestCase):
    def test_symbol_defined_later_gets_a_correction(self):
        report = program(
            "FORW    START   1000",
            "        LDA     LATER",
            "        STA     LATER",
            "        RSUB",
            "LATER   RSUB",
            "        END     FORW",
        )
        self.assertTrue(report.ok, [error.render() for error in report.errors])
        image = memory_image(report)
        self.assertEqual(bytes_at(image, 0x1000, 3), bytes.fromhex("032006"))
        self.assertEqual(bytes_at(image, 0x1003, 3), bytes.fromhex("0F2003"))
        later = next(record for record in report.symbols if record.name == "LATER")
        self.assertTrue(later.defined)
        self.assertEqual(later.address, 0x1009)

    def test_word_forward_reference_is_corrected(self):
        report = program(
            "WORDF   START   1000",
            "        WORD    LATER",
            "        RSUB",
            "LATER   RSUB",
            "        END     WORDF",
        )
        self.assertTrue(report.ok)
        self.assertTrue(
            any(
                record.start == 0x1000
                and record.data == bytes.fromhex("001006")
                and record.mask == 0x03F
                for record in report.t_records
            )
        )

    def test_undefined_symbol_at_end_is_an_error(self):
        report = program(
            "UND     START   1000",
            "        LDA     MISSING",
            "        END     UND",
        )
        self.assertFalse(report.ok)
        messages = [error.message for error in report.errors]
        self.assertIn("undefined symbol MISSING", messages)
        self.assertEqual(report.errors[0].line_number, 2)


class TestLiterals(unittest.TestCase):
    def test_pool_at_ltorg_and_end(self):
        report = program(
            "LIT     START   1000",
            "        LDA     =C'EOF'",
            "        STA     =C'EOF'",
            "        LTORG",
            "        LDA     =X'F1'",
            "        END     LIT",
        )
        self.assertTrue(report.ok, [error.render() for error in report.errors])
        literals = {record.text: record for record in report.literals}
        self.assertEqual(literals["=C'EOF'"].address, 0x1006)
        self.assertEqual(literals["=X'F1'"].address, 0x100C)
        self.assertTrue(all(record.placed for record in report.literals))
        self.assertEqual(len(report.literals), 2)

    def test_literal_pool_bytes_are_written(self):
        report = program(
            "LIT     START   0",
            "        LDA     =C'EOF'",
            "        END     LIT",
        )
        self.assertTrue(report.ok)
        image = memory_image(report)
        self.assertEqual(bytes_at(image, 3, 3), b"EOF")

    def test_two_equal_literals_share_one_entry(self):
        report = program(
            "LIT     START   0",
            "        LDA     =C'A'",
            "        STA     =C'A'",
            "        END     LIT",
        )
        self.assertEqual(len(report.literals), 1)
        image = memory_image(report)
        self.assertEqual(bytes_at(image, 6, 1), b"A")

    def test_invalid_literal_does_not_occupy_pool_space(self):
        report = program(
            "BADLIT  START   1000",
            "        LDA     =X'GZ'",
            "        LDA     =X'01'",
            "        RSUB",
            "        LTORG",
            "        END     BADLIT",
        )
        self.assertFalse(report.ok)
        self.assertTrue(any("bad hex digit" in error.message for error in report.errors))
        bad, good = report.literals
        self.assertIsNone(bad.address)
        self.assertFalse(bad.placed)
        self.assertEqual(good.address, 0x1009)
        self.assertEqual(report.program_length, 0xA)


class TestErrorHandling(unittest.TestCase):
    def test_empty_source(self):
        report = asm("")
        self.assertFalse(report.ok)
        self.assertEqual(report.errors[0].message, "empty source file")

    def test_first_statement_must_be_start(self):
        report = program("        RSUB", "        END")
        self.assertTrue(any("must be START" in error.message for error in report.errors))

    def test_missing_end(self):
        report = program("NOEND   START   1000", "        RSUB")
        self.assertTrue(any("missing END" in error.message for error in report.errors))

    def test_duplicate_label(self):
        report = program(
            "DUP     START   1000",
            "A       RSUB",
            "A       RSUB",
            "        END     DUP",
        )
        self.assertTrue(any("duplicate label A" in error.message for error in report.errors))
        duplicate = next(error for error in report.errors if "duplicate" in error.message)
        self.assertEqual(duplicate.line_number, 3)

    def test_unknown_instruction_keeps_locctr(self):
        report = program(
            "BAD     START   1000",
            "        FLY     A",
            "        RSUB",
            "        END     BAD",
        )
        self.assertTrue(any("unknown instruction" in error.message for error in report.errors))
        self.assertTrue(any(record.start == 0x1000 and record.data == b"\x4F\x00\x00" for record in report.t_records))
        self.assertEqual(report.program_length, 3)

    def test_out_of_range_forward_correction(self):
        report = program(
            "RANGE   START   0",
            "        LDA     FAR",
            "        END     RANGE",
            "        RESB    3000",
            "FAR     RSUB",
        )
        self.assertTrue(any("out of range" in error.message for error in report.errors))

    def test_format6_forward_address_above_ffff(self):
        report = program(
            "F6      START   0",
            "        &LDA    FAR",
            "        RESB    65536",
            "FAR     RSUB",
            "        END     F6",
        )
        self.assertTrue(any("above FFFF" in error.message for error in report.errors))

    def test_format5_constant_error(self):
        report = program(
            "F5      START   0",
            "        ADDK    X,300",
            "        END     F5",
        )
        self.assertTrue(any("0 to 255" in error.message for error in report.errors))


class TestEntryPoint(unittest.TestCase):
    def test_end_without_operand_uses_first_executable(self):
        report = program(
            "FIRST   START   1000",
            "        LDA     #1",
            "        RSUB",
            "        END",
        )
        self.assertEqual(report.entry_point, 0x1000)

    def test_end_operand_can_be_a_symbol(self):
        report = program(
            "ENTRY   START   1000",
            "        LDA     #1",
            "TARGET  RSUB",
            "        END     TARGET",
        )
        self.assertEqual(report.entry_point, 0x1003)

    def test_end_operand_can_be_the_program_name(self):
        report = program(
            "ENTRY   START   1000",
            "        RSUB",
            "        END     ENTRY",
        )
        self.assertEqual(report.entry_point, 0x1000)

    def test_start_without_operand_defaults_to_zero(self):
        report = program("ZERO    START", "        RSUB", "        END     ZERO")
        self.assertEqual(report.start_address, 0)
        self.assertTrue(report.ok)


if __name__ == "__main__":
    unittest.main()
