"""Tests for codenotes. Run with: python -m unittest discover tests"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import codenotes  # noqa: E402


class Case(unittest.TestCase):
    """Each test runs inside its own empty project folder."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)

    def run_cli(self, *args):
        """Run a command and return (exit code, printed text)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = codenotes.main(list(args))
        return code, out.getvalue()

    def file(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path


class CommandLine(Case):
    def test_no_command_prints_help(self):
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("usage: codenotes", out)

    def test_root_is_found_from_a_subfolder(self):
        self.file("notes/_template.md", "")
        self.file("src/deep/x.py", "")
        self.assertEqual(codenotes.find_root(self.root / "src/deep"), self.root)

    def test_missing_root_is_explained(self):
        with self.assertRaisesRegex(codenotes.Problem, "codenotes init"):
            codenotes.find_root(self.root)

    def test_init_twice_keeps_an_edited_template(self):
        self.assertEqual(self.run_cli("init")[0], 0)
        template = self.root / "notes/_template.md"
        template.write_text("mine")
        self.assertEqual(self.run_cli("init")[0], 0)
        self.assertEqual(template.read_text(), "mine")


if __name__ == "__main__":
    unittest.main()
