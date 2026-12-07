"""Tests for the application façade shared by the CLI and the GUI."""

import tempfile
import unittest
from pathlib import Path

from app.service import (
    DEFAULT_OUTPUT_DIR,
    PROJECT_ROOT,
    SAMPLE_SOURCE,
    AssemblerService,
    base_name_for,
    load_sample,
)


class TestBaseName(unittest.TestCase):
    def test_testfw(self):
        self.assertEqual(base_name_for("input/TESTFW.txt"), "TESTFW_student")
        self.assertEqual(base_name_for(Path("input/TESTFW.txt")), "TESTFW_student")

    def test_other_names(self):
        self.assertEqual(base_name_for("demo.sic"), "demo_student")
        self.assertEqual(base_name_for("PROG"), "PROG_student")

    def test_empty_name_falls_back(self):
        self.assertEqual(base_name_for(""), "program_student")


class TestService(unittest.TestCase):
    def setUp(self):
        self.service = AssemblerService()
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_assemble_text(self):
        report = self.service.assemble_text(
            "PROG    START   1000\n        RSUB\n        END     PROG\n",
            "PROG",
        )
        self.assertTrue(report.ok)
        self.assertEqual(report.program_name, "PROG")

    def test_write_outputs_creates_the_three_files(self):
        report = self.service.assemble_text(
            "PROG    START   0\n        RSUB\n        END     PROG\n"
        )
        files = self.service.write_outputs(report, "DEMO_student", self.directory)
        self.assertEqual(
            [path.name for path in files.as_list()],
            ["DEMO_student_obj.txt", "DEMO_student_trace.txt", "DEMO_student_rearranged.txt"],
        )
        self.assertEqual(files.object_path.read_text(encoding="utf-8"), report.object_text)
        self.assertEqual(files.trace_path.read_text(encoding="utf-8"), report.trace_text)
        self.assertEqual(
            files.rearranged_path.read_text(encoding="utf-8"),
            report.rearranged_source,
        )

    def test_write_outputs_creates_missing_directory(self):
        report = self.service.assemble_text(
            "PROG    START   0\n        RSUB\n        END     PROG\n"
        )
        nested = self.directory / "a" / "b"
        files = self.service.write_outputs(report, "X", nested)
        self.assertTrue(files.object_path.is_file())

    def test_assemble_and_write(self):
        source = self.directory / "SAMPLE.txt"
        source.write_text(
            "SAMPLE  START   0\n        RSUB\n        END     SAMPLE\n",
            encoding="utf-8",
        )
        report, files = self.service.assemble_and_write(source, self.directory / "out")
        self.assertTrue(report.ok)
        self.assertEqual(files.object_path.parent.name, "out")
        self.assertEqual(files.object_path.name, "SAMPLE_student_obj.txt")

    def test_assemble_file_of_official_program(self):
        report = self.service.assemble_file(SAMPLE_SOURCE)
        self.assertTrue(report.ok)
        self.assertEqual(report.program_name, "TESTFW")
        self.assertEqual(report.program_length, 0x28)


class TestPaths(unittest.TestCase):
    def test_constants_point_inside_the_project(self):
        self.assertEqual(DEFAULT_OUTPUT_DIR, PROJECT_ROOT / "output")
        self.assertTrue(SAMPLE_SOURCE.is_file())

    def test_load_sample(self):
        text, hint = load_sample()
        self.assertEqual(hint, "TESTFW")
        self.assertIn("START", text)
        self.assertIn("END", text)


if __name__ == "__main__":
    unittest.main()
