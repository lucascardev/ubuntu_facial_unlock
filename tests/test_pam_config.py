import unittest
from pathlib import Path
from types import SimpleNamespace

from facial_unlock import GUARD, add_block, managed_block, remove_block, system_mode_content, package_content


GDM = """#%PAM-1.0
auth requisite pam_nologin.so
auth required pam_succeed_if.so user != root quiet_success
@include common-auth
auth optional pam_gnome_keyring.so
@include common-account
@include common-session
@include common-password
"""
COMMON = """auth [success=1 default=ignore] pam_unix.so nullok
auth requisite pam_deny.so
auth required pam_permit.so
auth optional pam_cap.so
"""
SUDO = """#%PAM-1.0
session required pam_limits.so
session required pam_env.so readenv=1 user_readenv=0
@include common-auth
@include common-account
@include common-session-noninteractive
"""
ACCOUNT = SimpleNamespace(pw_name="ana", pw_uid=1000)
MODULE = Path("/usr/lib/security/pam_howdy.so")


class PamConfigTests(unittest.TestCase):
    def enable(self, gdm=GDM, common=COMMON):
        return add_block(gdm, common, ACCOUNT, MODULE)

    def test_password_stack_follows_guard_and_howdy(self):
        result = self.enable()
        block = managed_block(result)
        self.assertIn(f"auth [success=ignore default=3] {GUARD} ana 1000 lock", block[0])
        self.assertIn(f"auth [success=1 default=ignore] {MODULE}", block[0])
        self.assertIn(f"auth sufficient {GUARD} ana 1000 confirm", block[0])
        self.assertLess(result.index("pam_nologin.so"), block.start())
        self.assertLess(result.index("@include common-auth"), result.index(f"{GUARD} ana 1000 password"))
        self.assertLess(result.index(f"{GUARD} ana 1000 password"), block.end())

    def test_enable_is_idempotent_and_disable_restores_original_bytes(self):
        enabled = self.enable()
        self.assertEqual(self.enable(enabled), enabled)
        self.assertEqual(remove_block(enabled), GDM)
        self.assertEqual(remove_block(GDM), GDM)

    def test_disable_preserves_changes_outside_the_managed_block(self):
        change = "session optional pam_keyinit.so\n"
        self.assertEqual(remove_block(self.enable() + change), GDM + change)

    def test_existing_biometric_or_second_factor_policy_is_rejected(self):
        with self.assertRaises(ValueError):
            self.enable(common=COMMON + "auth required pam_u2f.so\n")
        with self.assertRaises(ValueError):
            self.enable(gdm=GDM + "auth sufficient pam_howdy.so\n")

    def test_preceding_jump_cannot_skip_guard(self):
        altered = GDM.replace("@include common-auth", "auth [success=2 default=ignore] pam_unix.so\n@include common-auth")
        with self.assertRaises(ValueError):
            self.enable(gdm=altered)

    def test_modified_block_is_rejected(self):
        with self.assertRaises(ValueError):
            remove_block(self.enable().replace("default=3", "default=ignore"))

    def test_migrate_the_previous_gdm_configuration(self):
        legacy = add_block(SUDO, COMMON, ACCOUNT, MODULE, "sudo")
        old_block = managed_block(legacy)[0]
        old_gdm = GDM.replace("@include common-auth", old_block + "@include common-auth")
        self.assertEqual(self.enable(gdm=old_gdm), self.enable())

    def test_polkit_has_scan_cleanup_and_password_fallback(self):
        polkit = "@include common-auth\n@include common-account\n"
        result = add_block(polkit, COMMON, ACCOUNT, MODULE, "polkit-1")
        block = managed_block(result)
        self.assertIn("[success=ignore default=2]", block[0])
        self.assertIn(f"{GUARD} ana 1000 stop", block[0])
        self.assertLess(block.start(), result.index("@include common-auth"))
        self.assertEqual(remove_block(result), polkit)

    def test_automatic_polkit_preserves_fallback_and_explicit_mode(self):
        base = "@include common-auth\n@include common-account\n"
        manual = add_block(base, COMMON, ACCOUNT, MODULE, "polkit-1")
        auto = system_mode_content(manual, ACCOUNT, True)
        self.assertEqual(auto, manual.replace("ana 1000\n", "ana 1000 auto\n", 1))
        self.assertTrue(managed_block(auto)["auto"])
        self.assertEqual(system_mode_content(auto, ACCOUNT, True), auto)
        self.assertEqual(system_mode_content(auto, ACCOUNT, False), manual)
        self.assertEqual(package_content(auto, "polkit-1", False), auto)
        self.assertEqual(remove_block(auto), base)

    def test_mode_requires_active_polkit_for_same_account(self):
        manual = add_block("@include common-auth\n", COMMON, ACCOUNT, MODULE, "polkit-1")
        for content in ("", self.enable(), add_block(SUDO, COMMON, ACCOUNT, MODULE, "sudo"),
                        manual.replace("ana 1000", "ana 1001"), manual.replace("ana 1000", "bob 1000")):
            with self.assertRaises(ValueError):
                system_mode_content(content, ACCOUNT, True)

    def test_sudo_services_keep_password_and_session_rules(self):
        for service in ("sudo", "sudo-i"):
            with self.subTest(service=service):
                content = SUDO if service == "sudo" else SUDO.replace("-noninteractive", "")
                enabled = add_block(content, COMMON, ACCOUNT, MODULE, service)
                block = managed_block(enabled)
                self.assertLess(enabled.index("pam_limits.so"), block.start())
                self.assertEqual(block.end(), enabled.index("@include common-auth"))
                self.assertEqual(remove_block(enabled), content)

    def test_unexpected_sudo_auth_rule_is_rejected(self):
        content = SUDO.replace("@include common-auth", "auth sufficient pam_permit.so\n@include common-auth")
        with self.assertRaises(ValueError):
            add_block(content, COMMON, ACCOUNT, MODULE, "sudo")


if __name__ == "__main__":
    unittest.main()
