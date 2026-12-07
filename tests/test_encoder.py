"""Tests for R3 encoding: Formats 1-6, WORD and BYTE."""

import unittest

from sicxe.encoder import encode_byte, encode_line, encode_word
from sicxe.machine import MASK_FORMAT4, MASK_FORMAT6, MASK_WORD, opcode_of
from sicxe.syntax import parse_line
from sicxe.tables import LiteralTable, SymbolTable


def statement(text):
    line = parse_line(1, text)
    assert line is not None
    return line


def symtab(**values):
    table = SymbolTable()
    for name, address in values.items():
        table.declare(name, address)
    return table


def enc(text, address=0x1000, symbols=None, literals=None):
    return encode_line(
        statement(text),
        address,
        symbols or SymbolTable(),
        literals or LiteralTable(),
    )


class TestOpcodeTable(unittest.TestCase):
    def test_removed_control_instructions_are_rejected(self):
        for mnemonic in ("SIO", "HIO", "TIO"):
            self.assertIsNone(opcode_of(mnemonic), mnemonic)
            self.assertIn("unknown instruction", enc(f"        {mnemonic}").error)

    def test_standard_instructions_are_present(self):
        expected = {
            "FIX": 0xC4,
            "FLOAT": 0xC0,
            "NORM": 0xC8,
            "SHIFTL": 0xA4,
            "SHIFTR": 0xA8,
            "RSUB": 0x4C,
            "SSK": 0xEC,
            "ADDK": 0xF8,
            "SUBK": 0xF9,
        }
        for mnemonic, value in expected.items():
            info = opcode_of(mnemonic)
            self.assertIsNotNone(info, mnemonic)
            self.assertEqual(info.value, value, mnemonic)


class TestFormat1(unittest.TestCase):
    def test_single_byte_instructions(self):
        for text, expected in (
            ("        FIX", "C4"),
            ("        FLOAT", "C0"),
            ("        NORM", "C8"),
        ):
            result = enc(text)
            self.assertIsNone(result.error, text)
            self.assertEqual(result.data, bytes.fromhex(expected), text)


class TestFormat2(unittest.TestCase):
    def test_two_registers(self):
        result = enc("        ADDR    A,X")
        self.assertIsNone(result.error)
        self.assertEqual(result.data, bytes.fromhex("9001"))

    def test_single_register(self):
        self.assertEqual(enc("        CLEAR   A").data, bytes.fromhex("B400"))
        self.assertEqual(enc("        TIXR    X").data, bytes.fromhex("B810"))

    def test_svc(self):
        self.assertEqual(enc("        SVC     15").data, bytes.fromhex("B0F0"))

    def test_svc_out_of_range(self):
        self.assertIn("0 to 15", enc("        SVC     16").error)

    def test_shift_left(self):
        self.assertEqual(enc("        SHIFTL  A,1").data, bytes.fromhex("A400"))
        self.assertEqual(enc("        SHIFTL  X,4").data, bytes.fromhex("A413"))

    def test_shift_right(self):
        self.assertEqual(enc("        SHIFTR  L,16").data, bytes.fromhex("A82F"))

    def test_shift_count_range(self):
        for text in ("        SHIFTL  A,0", "        SHIFTR  X,17"):
            result = enc(text)
            self.assertEqual(result.data, b"", text)
            self.assertIn("1 to 16", result.error, text)

    def test_shift_count_must_be_decimal(self):
        self.assertIn("1 to 16", enc("        SHIFTL  A,X").error)

    def test_shift_bad_register(self):
        self.assertIn("bad register", enc("        SHIFTL  Q,1").error)

    def test_missing_register(self):
        self.assertIn("two registers", enc("        ADDR    A").error)

    def test_bad_register(self):
        self.assertIn("bad register", enc("        ADDR    Q,X").error)


class TestFormat3(unittest.TestCase):
    def test_simple_pc_relative(self):
        result = enc("        LDA     BUF", symbols=symtab(BUF=0x1006))
        self.assertIsNone(result.error)
        self.assertEqual(result.data, bytes.fromhex("032003"))

    def test_immediate_number(self):
        result = enc("        LDA     #5")
        self.assertIsNone(result.error)
        self.assertEqual(result.data, bytes.fromhex("010005"))

    def test_immediate_label_is_pc_relative(self):
        result = enc("        LDA     #LABEL", symbols=symtab(LABEL=0x1006))
        self.assertEqual(result.data, bytes.fromhex("012003"))

    def test_indirect(self):
        result = enc("        LDA     @PTR", symbols=symtab(PTR=0x1006))
        self.assertEqual(result.data, bytes.fromhex("022003"))

    def test_indexed(self):
        result = enc("        LDA     BUF,X", symbols=symtab(BUF=0x1006))
        self.assertEqual(result.data, bytes.fromhex("03A003"))

    def test_negative_displacement(self):
        result = enc("        LDA     BUF", address=0x1010, symbols=symtab(BUF=0x1006))
        self.assertIsNone(result.error)
        self.assertEqual(result.data, bytes.fromhex("032FF3"))

    def test_out_of_range(self):
        result = enc("        LDA     FAR", symbols=symtab(FAR=0x3000))
        self.assertEqual(result.data, b"")
        self.assertIn("out of range", result.error)

    def test_forward_reference_is_a_dummy(self):
        result = enc("        LDA     LATER")
        self.assertIsNone(result.error)
        self.assertTrue(result.deferred)
        self.assertEqual(result.pending_name, "LATER")
        self.assertEqual(result.data, bytes.fromhex("032000"))
        self.assertEqual(result.mask, 0)

    def test_rsub(self):
        self.assertEqual(enc("        RSUB").data, bytes.fromhex("4F0000"))

    def test_ssk(self):
        result = enc("        SSK     BUF", symbols=symtab(BUF=0x1006))
        self.assertIsNone(result.error)
        self.assertEqual(result.data, bytes.fromhex("EF2003"))

    def test_ssk_forward_reference_is_a_dummy(self):
        result = enc("        SSK     LATER")
        self.assertTrue(result.deferred)
        self.assertEqual(result.data, bytes.fromhex("EF2000"))
        self.assertEqual(result.mask, 0)

    def test_rsub_rejects_operand(self):
        result = enc("        RSUB    BUF")
        self.assertIsNone(result.error)
        self.assertEqual(result.data, bytes.fromhex("4F0000"))

    def test_missing_operand(self):
        self.assertIn("missing operand", enc("        LDA").error)


class TestFormat4(unittest.TestCase):
    def test_direct_address_is_relocatable(self):
        result = enc("        +STA    BUF", symbols=symtab(BUF=0x1010))
        self.assertIsNone(result.error)
        self.assertEqual(result.data, bytes.fromhex("0F101010"))
        self.assertEqual(result.mask, MASK_FORMAT4)

    def test_immediate_constant_is_not_relocatable(self):
        result = enc("        +LDA    #1000")
        self.assertEqual(result.data, bytes.fromhex("011003E8"))
        self.assertEqual(result.mask, 0)

    def test_immediate_label_is_relocatable(self):
        result = enc("        +LDA    #LABEL", symbols=symtab(LABEL=0x12345))
        self.assertEqual(result.data, bytes.fromhex("01112345"))
        self.assertEqual(result.mask, MASK_FORMAT4)

    def test_numeric_address(self):
        result = enc("        +LDA    4660")
        self.assertEqual(result.data, bytes.fromhex("03101234"))

    def test_forward_reference_is_a_dummy(self):
        result = enc("        +LDA    LATER")
        self.assertTrue(result.deferred)
        self.assertEqual(result.data, bytes.fromhex("03100000"))
        self.assertEqual(result.mask, 0)

    def test_address_above_twenty_bits(self):
        self.assertIn(
            "20 bits", enc("        +LDA    TOOFAR", symbols=symtab(TOOFAR=0x100000)).error
        )


class TestFormat6(unittest.TestCase):
    def test_direct_16_bit(self):
        result = enc("        &LDA    BUF", symbols=symtab(BUF=0x1010))
        self.assertIsNone(result.error)
        self.assertEqual(result.data, bytes.fromhex("001010"))
        self.assertEqual(result.mask, MASK_FORMAT6)

    def test_numeric_address(self):
        result = enc("        &LDA    4660")
        self.assertEqual(result.data, bytes.fromhex("001234"))

    def test_rejects_indexed(self):
        self.assertIn("indexed", enc("        &LDA    BUF,X").error)

    def test_rejects_immediate(self):
        self.assertIn("immediate", enc("        &LDA    #5").error)

    def test_rejects_indirect(self):
        self.assertIn("indirect", enc("        &LDA    @BUF").error)

    def test_address_above_ffff(self):
        result = enc("        &LDA    FAR", symbols=symtab(FAR=0x10000))
        self.assertIn("above FFFF", result.error)

    def test_forward_reference_is_a_dummy(self):
        result = enc("        &LDA    LATER")
        self.assertTrue(result.deferred)
        self.assertEqual(result.data, bytes.fromhex("000000"))


class TestFormat5(unittest.TestCase):
    def test_addk(self):
        self.assertEqual(enc("        ADDK    X,5").data, bytes.fromhex("F81005"))

    def test_subk(self):
        self.assertEqual(enc("        SUBK    L,255").data, bytes.fromhex("F920FF"))

    def test_register_restriction(self):
        self.assertIn("not allowed", enc("        ADDK    F,1").error)

    def test_constant_range(self):
        self.assertIn("0 to 255", enc("        ADDK    X,256").error)

    def test_missing_constant(self):
        self.assertIn("register and a constant", enc("        ADDK    X").error)


class TestDataDirectives(unittest.TestCase):
    def test_word_number(self):
        result = encode_word(statement("        WORD    5"), 0, SymbolTable(), LiteralTable())
        self.assertEqual(result.data, bytes.fromhex("000005"))

    def test_word_negative(self):
        result = encode_word(statement("        WORD    -3"), 0, SymbolTable(), LiteralTable())
        self.assertEqual(result.data, bytes.fromhex("FFFFFD"))

    def test_word_max(self):
        result = encode_word(
            statement("        WORD    16777215"), 0, SymbolTable(), LiteralTable()
        )
        self.assertEqual(result.data, bytes.fromhex("FFFFFF"))

    def test_word_too_large(self):
        result = encode_word(
            statement("        WORD    16777216"), 0, SymbolTable(), LiteralTable()
        )
        self.assertIn("does not fit", result.error)

    def test_word_label_is_relocatable(self):
        result = encode_word(
            statement("        WORD    BUF"),
            0,
            symtab(BUF=0x1010),
            LiteralTable(),
        )
        self.assertEqual(result.data, bytes.fromhex("001010"))
        self.assertEqual(result.mask, MASK_WORD)

    def test_word_forward_reference(self):
        result = encode_word(statement("        WORD    LATER"), 0, SymbolTable(), LiteralTable())
        self.assertTrue(result.deferred)
        self.assertEqual(result.data, bytes.fromhex("000000"))

    def test_word_list_is_rejected(self):
        result = encode_word(
            statement("        WORD    3,4,70"), 0, SymbolTable(), LiteralTable()
        )
        self.assertEqual(result.data, b"")
        self.assertIsNotNone(result.error)

    def test_byte_character(self):
        self.assertEqual(encode_byte(statement("        BYTE    C'EOF'")).data, b"EOF")

    def test_byte_hex(self):
        self.assertEqual(encode_byte(statement("        BYTE    X'F1'")).data, b"\xF1")

    def test_byte_odd_hex_digits(self):
        result = encode_byte(statement("        BYTE    X'ABC'"))
        self.assertEqual(result.data, b"")
        self.assertIn("odd number", result.error)

    def test_byte_empty_constant(self):
        self.assertIn("empty constant", encode_byte(statement("        BYTE    C''")).error)


class TestPrefixes(unittest.TestCase):
    def test_plus_on_format_3_selects_format_4(self):
        result = enc("        +LDA    BUF", symbols=symtab(BUF=0x1000))
        self.assertIsNone(result.error)
        self.assertEqual(len(result.data), 4)

    def test_ampersand_on_format_3_selects_format_6(self):
        result = enc("        &LDA    BUF", symbols=symtab(BUF=0x1000))
        self.assertIsNone(result.error)
        self.assertEqual(len(result.data), 3)

    def test_prefix_on_other_formats_is_an_error(self):
        for text in (
            "        +FIX",
            "        &FIX",
            "        +CLEAR  A",
            "        &ADDR   A,X",
            "        +ADDK   X,1",
            "        &SUBK   X,1",
        ):
            result = enc(text)
            self.assertEqual(result.data, b"", text)
            self.assertIn("prefix", result.error, text)


class TestDirectivesAndUnknown(unittest.TestCase):
    def test_directives_emit_no_bytes(self):
        for text in (
            "        START   1000",
            "        END",
            "        LTORG",
            "        RESW    2",
            "        RESB    10",
        ):
            result = enc(text)
            self.assertIsNone(result.error, text)
            self.assertEqual(result.data, b"", text)

    def test_unknown_instruction(self):
        self.assertIn("unknown instruction", enc("        FLY     A").error)


if __name__ == "__main__":
    unittest.main()
