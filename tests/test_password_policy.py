from unittest import TestCase
from unittest.mock import patch

from pam import policy


class PasswordPolicyTests(TestCase):
    def setUp(self):
        self.wifi = {"uuid": "abc", "bssid": "00:11:22:33:44:55", "security": "sae"}
        self.clock = patch.object(policy, "seconds_since_boot", return_value=30_000)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def test_six_hours_requires_password_at_the_boundary(self):
        stamp = {"at": 30_000 - policy.PASSWORD_WINDOW + 1}
        self.assertTrue(policy.access_allowed(stamp, [], lambda: None))
        stamp["at"] -= 1
        self.assertFalse(policy.access_allowed(stamp, [], lambda: None))

    def test_trusted_wifi_extends_only_a_password_from_this_boot(self):
        self.assertTrue(policy.access_allowed({"at": 100}, [self.wifi], lambda: self.wifi))
        self.assertFalse(policy.access_allowed({}, [self.wifi], lambda: self.wifi))
        self.assertFalse(policy.access_allowed({"at": 30_001}, [self.wifi], lambda: self.wifi))

    def test_another_access_point_or_disconnected_wifi_requires_password(self):
        stamp = {"at": 100}
        another_ap = dict(self.wifi, bssid="00:11:22:33:44:66")
        self.assertFalse(policy.access_allowed(stamp, [self.wifi], lambda: another_ap))
        self.assertFalse(policy.access_allowed(stamp, [self.wifi], lambda: None))

    def test_trust_shares_password_window_without_renewing_it(self):
        for age, accepted in [(0, True), (1080, True), (21599, True), (21600, False),
                              (21601, False), (-1, False)]:
            with self.subTest(age=age):
                self.check_trust({"at": 30000 - age, "wifi": self.wifi}, self.wifi, accepted)

    def test_trust_requires_password_on_same_access_point(self):
        stamp = {"at": 29990, "wifi": self.wifi}
        self.check_trust({}, self.wifi, False)
        self.check_trust(stamp, None, False)
        self.check_trust(stamp, dict(self.wifi, bssid="00:11:22:33:44:66"), False)
        self.check_trust(stamp, dict(self.wifi, uuid="def"), False)

    def check_trust(self, stamp, current, accepted):
        with (patch.object(policy.os, "geteuid", return_value=0),
              patch.object(policy.sys, "argv", ["policy.py", "trust", "1000"]),
              patch.object(policy, "read_json", side_effect=[stamp, []]),
              patch.object(policy, "active_wifi", return_value=current),
              patch.object(policy, "save_json") as save, patch("builtins.print")):
            self.assertEqual(policy.main(), 0 if accepted else 1)
            if accepted:
                save.assert_called_once_with(policy.SETTINGS / "wifi-1000.json", [current], 0o700)
            else:
                save.assert_not_called()
