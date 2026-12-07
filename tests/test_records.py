"""Tests for H/T/E records, cutting rules and relocation masks (R6)."""

import unittest

from sicxe.machine import MASK_FORMAT4, MASK_FORMAT6, MASK_WORD
from sicxe.records import RecordWriter, TextRecord


class TestTextRecord(unittest.TestCase):
    def test_length_and_render(self):
        record = TextRecord(start=0x1000, data=b"\x01\x02", mask=0x01F)
        self.assertEqual(record.length, 2)
        self.assertEqual(record.render(), "T0010000201F0102")

    def test_render_without_mask(self):
        record = TextRecord(start=0x2A, data=bytes.fromhex("4F4B"))
        self.assertEqual(record.render(), "T00002A020004F4B")


class TestRecordWriter(unittest.TestCase):
    def test_contiguous_plain_items_share_one_record(self):
        writer = RecordWriter("PROG", 0x1000)
        writer.write(0x1000, bytes.fromhex("010203"))
        writer.write(0x1003, bytes.fromhex("040506"))
        records = writer.text_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].start, 0x1000)
        self.assertEqual(records[0].data, bytes.fromhex("010203040506"))
        self.assertEqual(records[0].mask, 0)

    def test_thirty_byte_cutting(self):
        writer = RecordWriter("PROG", 0)
        writer.write(0x1000, bytes(range(40)))
        records = writer.text_records()
        self.assertEqual([record.length for record in records], [30, 10])
        self.assertEqual([record.start for record in records], [0x1000, 0x101E])

    def test_relocatable_item_ends_the_record(self):
        writer = RecordWriter("PROG", 0)
        writer.write(0x1000, bytes.fromhex("010005"))
        writer.write(0x1003, bytes.fromhex("0F100002"), MASK_FORMAT4)
        writer.write(0x1007, bytes.fromhex("4C0000"))
        records = writer.text_records()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].start, 0x1000)
        self.assertEqual(records[0].data, bytes.fromhex("0100050F100002"))
        self.assertEqual(records[0].mask, MASK_FORMAT4)
        self.assertEqual(records[1].start, 0x1007)
        self.assertEqual(records[1].mask, 0)

    def test_forward_dummy_does_not_force_a_cut(self):
        writer = RecordWriter("PROG", 0)
        writer.write(0x1000, bytes.fromhex("0C0000"))
        writer.write(0x1003, bytes.fromhex("1B2000"))
        writer.write(0x1006, bytes.fromhex("332000"))
        records = writer.text_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].length, 9)
        self.assertEqual(records[0].mask, 0)

    def test_correction_is_a_standalone_record_after_flush(self):
        writer = RecordWriter("PROG", 0)
        writer.write(0x1000, bytes.fromhex("0C0000"))
        writer.write(0x1003, bytes.fromhex("1B2000"))
        writer.correction(0x1000, bytes.fromhex("0C0024"), MASK_FORMAT6)
        records = writer.text_records()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].start, 0x1000)
        self.assertEqual(records[0].data, bytes.fromhex("0C00001B2000"))
        self.assertEqual(records[1].start, 0x1000)
        self.assertEqual(records[1].data, bytes.fromhex("0C0024"))
        self.assertEqual(records[1].mask, MASK_FORMAT6)

    def test_snapshot_marks_the_open_record(self):
        writer = RecordWriter("PROG", 0)
        writer.write(0x1000, bytes.fromhex("010005"))
        self.assertIn("(open)", writer.snapshot()[0])
        writer.flush()
        self.assertNotIn("(open)", writer.snapshot()[0])

    def test_masks_accumulate_only_for_the_last_item(self):
        writer = RecordWriter("PROG", 0)
        writer.write(0x1000, bytes.fromhex("0F101010"), MASK_FORMAT4)
        writer.write(0x1004, bytes.fromhex("001010"), MASK_FORMAT6)
        writer.write(0x1007, bytes.fromhex("001010"), MASK_WORD)
        records = writer.text_records()
        self.assertEqual([record.mask for record in records], [MASK_FORMAT4, MASK_FORMAT6, MASK_WORD])


class TestHeaderAndEnd(unittest.TestCase):
    def test_h_record_pads_and_truncates_the_name(self):
        writer = RecordWriter("verylongname", 0x1000)
        self.assertEqual(writer.h_record(0xCF), "HVERYLO0010000000CF")

    def test_h_record_pads_short_name(self):
        writer = RecordWriter("A", 0)
        self.assertEqual(writer.h_record(0), "HA     000000000000")

    def test_e_record(self):
        self.assertEqual(RecordWriter.e_record(0x1056), "E001056")

    def test_object_text(self):
        writer = RecordWriter("PROG", 0)
        writer.write(0, bytes.fromhex("4F4B"))
        text = writer.object_text(2, 0)
        self.assertEqual(text, "HPROG  000000000002\nT000000020004F4B\nE000000\n")


if __name__ == "__main__":
    unittest.main()
