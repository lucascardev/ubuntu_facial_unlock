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
