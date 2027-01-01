"""Validate a temporary user installation and its launchers."""
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
installer = runpy.run_path(str(ROOT / "install.py"))
change = installer["change"]


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="uncappop test ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.dest, self.command, self.items = installer["plan"](self.home)

    def test_installed_command_and_desktop(self):
        change(self.home, False)
        change(self.home, False)
        for path, data in self.items.items():
            self.assertEqual(path.read_bytes(), data)
        text = subprocess.check_output([str(self.command), "--version"], text=True)
        self.assertTrue(text.startswith("UncapPOP! "))
        entry = self.home / ".local/share/applications/uncappop.desktop"
        self.assertIn(f'Exec="{self.command}" gui', entry.read_text())
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", str(entry)], check=True)
        change(self.home, True)
        self.assertFalse(self.command.is_symlink())
        self.assertFalse(self.dest.exists())
        self.assertFalse(entry.exists())

    def test_preserves_modified_files(self):
        change(self.home, False)
        file = self.dest / "desktop.py"
        file.write_text("my changes")
        for removing in (True, False):
            with self.assertRaises(ValueError):
                change(self.home, removing)
            self.assertEqual(file.read_text(), "my changes")
            self.assertTrue(self.command.is_symlink())

    def test_unrelated_command_is_never_replaced(self):
        self.command.parent.mkdir(parents=True)
        self.command.write_text("existing")
        self.assertRaises(ValueError, change, self.home, False)
        self.assertEqual(self.command.read_text(), "existing")
        self.assertFalse(self.dest.exists())

    def test_no_privileged_or_background_installer(self):
        desktop = next(v for k, v in self.items.items() if k.suffix == ".desktop")
        self.assertNotIn(b"repair", desktop)
        self.assertNotIn(b"sudo", desktop)
        self.assertFalse(any("autostart" in str(p) for p in self.items))


if __name__ == "__main__":
    unittest.main()
