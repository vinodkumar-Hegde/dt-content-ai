"""Password setup must preserve existing access unless explicitly reset."""
from __future__ import annotations

import base64
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from brain.lan_auth import PasswordAuth
from brain.lan_setup import configure_password


class PasswordSetupTests(unittest.TestCase):
    def test_generated_password_is_private_and_setup_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory, patch("builtins.print"):
            directory = Path(directory)
            settings = SimpleNamespace(credentials_file=str(directory / "credentials.json"))
            configure_password(settings, username="employee", generated=True)
            login = directory / "login.txt"
            initial = hashlib.sha256(login.read_bytes()).digest()
            credential_digest = hashlib.sha256(Path(settings.credentials_file).read_bytes()).digest()
            self.assertEqual(login.stat().st_mode & 0o777, 0o600)
            configure_password(settings, username="employee", generated=True)
            self.assertEqual(hashlib.sha256(login.read_bytes()).digest(), initial)
            self.assertEqual(hashlib.sha256(Path(settings.credentials_file).read_bytes()).digest(), credential_digest)

    def test_explicit_password_reset_replaces_hash_and_removes_bootstrap_plaintext(self):
        with tempfile.TemporaryDirectory() as directory, patch("builtins.print"):
            directory = Path(directory)
            settings = SimpleNamespace(credentials_file=str(directory / "credentials.json"))
            configure_password(settings, username="employee", generated=True)
            password = "A different test password 456!"
            with patch("brain.lan_setup.getpass.getpass", side_effect=[password, password]):
                configure_password(settings, username="employee", generated=False, replace=True)
            authorization = "Basic " + base64.b64encode(("employee:" + password).encode()).decode()
            self.assertTrue(PasswordAuth.load(settings.credentials_file).verify(authorization))
            self.assertFalse((directory / "login.txt").exists())
