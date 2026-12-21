import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import facial_unlock as app
from test_pam_config import ACCOUNT, COMMON, GDM, MODULE, SUDO


class PackageIntegration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.paths = [root / name for name in ("gdm-password", "sudo", "sudo-i", "polkit-1")]
        self.original = [GDM, SUDO, SUDO, "@include common-auth\n@include common-account\n"]
        for path, original in zip(self.paths, self.original):
            enabled = app.add_block(original, COMMON, ACCOUNT, MODULE, path.name)
            path.write_text(enabled.replace("/usr/lib/facial-unlock/", "/usr/local/lib/facial-unlock/"))
        mock = patch.multiple(app, PAM=self.paths[0], SUDO_PAM=self.paths[1:3],
                              POLKIT=self.paths[3], POLKIT_DROPIN=root / "dropin",
                              trusted_file=lambda path: path)
        mock.start()
        self.addCleanup(mock.stop)

    def test_migrate_upgrade_remove(self):
        app.package_integrations(False)
        app.package_integrations(False)
        for path in self.paths:
            self.assertEqual(app.enrollment_for(path), "ana")
            self.assertNotIn("/usr/local/", path.read_text())
        app.package_integrations(True)
        self.assertEqual([p.read_text() for p in self.paths], self.original)

    def test_no_implicit_activation(self):
        self.paths[0].write_text(GDM)
        self.paths[3].unlink()
        app.package_integrations(False)
        self.assertEqual(self.paths[0].read_text(), GDM)
        self.assertFalse(self.paths[3].exists())

    def test_malformed_file_prevents_migration(self):
        self.paths[3].write_text(app.BEGIN)
        before = [p.read_text() for p in self.paths]
        with self.assertRaises(ValueError):
            app.package_integrations(False)
        self.assertEqual([p.read_text() for p in self.paths], before)
