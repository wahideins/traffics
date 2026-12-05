"""Tes aturan akun (murni Python)."""
import unittest

from apps.dashboard.services import accounts


class U:
    def __init__(self, pk, staff=False, superuser=False):
        self.pk, self.is_staff, self.is_superuser = pk, staff, superuser


class AccountRuleTests(unittest.TestCase):
    def test_username(self):
        self.assertEqual(accounts.validate_username(" budi ", lambda n: False), ("budi", ""))
        self.assertTrue(accounts.validate_username("a b", lambda n: False)[1])
        self.assertTrue(accounts.validate_username("ab", lambda n: False)[1])
        self.assertTrue(accounts.validate_username("budi", lambda n: True)[1])

    def test_password_pair(self):
        self.assertEqual(accounts.validate_password_pair("abc", "abc"), {})
        self.assertIn("password", accounts.validate_password_pair("", ""))
        self.assertIn("password2", accounts.validate_password_pair("abc", "abd"))
        self.assertIn("password", accounts.validate_password_pair("x" * 200, "x" * 200))

    def test_new_account_menggabung_error(self):
        name, errors = accounts.validate_new_account("a", "p", "q", lambda n: False)
        self.assertEqual(set(errors), {"username", "password2"})

    def test_can_manage(self):
        actor = U(1, staff=True)
        self.assertTrue(accounts.can_manage(U(2), actor)[0])
        self.assertFalse(accounts.can_manage(U(1), actor)[0])
        self.assertFalse(accounts.can_manage(U(3, staff=True), actor)[0])
        self.assertFalse(accounts.can_manage(U(4, superuser=True), actor)[0])


if __name__ == "__main__":
    unittest.main()
