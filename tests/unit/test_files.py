from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools import project_files as files


class ProjectFilesTests(TestCase):
    def test_utf8_and_atomic_replacement(self):
        with TemporaryDirectory() as folder, patch.object(files, "ROOT", Path(folder).resolve()):
            files.write_text("sample/a.txt", "café")
            files.replace_text("sample/a.txt", "fé", "ke")
            self.assertEqual(files.read_text("sample/a.txt"), "cake")
            with patch.object(files.os, "replace", side_effect=PermissionError), self.assertRaises(PermissionError):
                files.write_text("sample/a.txt", "partial")
            self.assertEqual(files.read_text("sample/a.txt"), "cake")

    def test_outside_and_runtime_paths_rejected(self):
        for name in ("../file.txt", "runtime/db.sqlite", ".git/config", "C:/a.txt"):
            with self.assertRaises(ValueError):
                files.project_path(name)
