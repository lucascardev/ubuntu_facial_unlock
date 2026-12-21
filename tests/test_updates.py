import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import facial_unlock as app


class Updates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.repo = self.directory / "remote"
        self.version = self.directory / "revision"
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.directory)
        script = self.repo / "install.sh"
        script.write_text('test "$1" = --update && git rev-parse HEAD > "$TEST_REVISION"\n')
        self.git("add", "install.sh")
        self.old = self.commit("first")
        self.new = self.commit("second")
        self.version.write_text(self.old)
        for mock in (
            patch.object(app, "VERSION", self.version),
            patch.object(app, "REPOSITORY", self.repo.as_uri()),
            patch.object(app.os, "geteuid", return_value=1000),
            patch.dict(app.os.environ, TEST_REVISION=str(self.version)),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def git(self, *args, cwd=None):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
             "-c", "commit.gpgsign=false", *args], cwd=cwd or self.repo, text=True
        ).strip()

    def commit(self, name):
        self.git("commit", "--allow-empty", "-qm", name)
        return self.git("rev-parse", "HEAD")

    def test_check_and_install(self):
        self.assertTrue(app.check_update()[1])
        self.assertEqual(app.installed_revision(), self.old)
        with patch("builtins.input", return_value="sim"):
            self.assertFalse(app.check_update(True)[1])
        self.assertEqual(app.installed_revision(), self.new)
        with patch("builtins.input", side_effect=AssertionError):
            self.assertFalse(app.check_update(True)[1])

    def test_cancel(self):
        with patch("builtins.input", return_value=""):
            self.assertTrue(app.check_update(True)[1])
        self.assertEqual(app.installed_revision(), self.old)

    def test_reject_downgrade(self):
        self.version.write_text(self.new)
        self.git("branch", "-m", "other")
        self.git("branch", "main", self.old)
        with self.assertRaisesRegex(ValueError, "divergente"):
            app.check_update(True)
        self.assertEqual(app.installed_revision(), self.new)

    def test_offline(self):
        with patch.object(app, "REPOSITORY", (self.directory / "missing").as_uri()):
            with self.assertRaisesRegex(ValueError, "GitHub"):
                app.check_update(True)
        self.assertEqual(app.installed_revision(), self.old)
