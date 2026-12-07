"""Local password credentials for the LAN gateway; no application database."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path


def write_private(path: Path, text: str) -> None:
    """Atomically write an owner-only file without logging its contents."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            os.chmod(temporary, 0o600)
            output.write(text)
            output.flush()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def password_record(username: str, password: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,64}", username):
        raise ValueError("Use a username of 1–64 letters, digits, dots, underscores, @ or hyphens.")
    if not 12 <= len(password) <= 256:
        raise ValueError("The LAN password must contain 12–256 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1,
                            maxmem=33554432, dklen=32)
    return {"version": 1, "username": username, "salt": salt.hex(), "digest": digest.hex()}


@dataclass(frozen=True)
class PasswordAuth:
    username: str
    salt: bytes
    digest: bytes

    @classmethod
    def load(cls, path: str | Path) -> PasswordAuth:
        path = Path(path)
        if path.stat().st_mode & 0o077:
            raise ValueError("The credentials file must be private: chmod 600 " + str(path))
        try:
            data = json.loads(path.read_text())
            salt, digest = bytes.fromhex(data["salt"]), bytes.fromhex(data["digest"])
            if data["version"] != 1 or len(salt) != 16 or len(digest) != 32 or not re.fullmatch(
                r"[A-Za-z0-9_.@-]{1,64}", data["username"],
            ):
                raise ValueError
            return cls(data["username"], salt, digest)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Invalid LAN credentials file. Run ./run-lan.sh --password to replace it.") from exc

    def verify(self, authorization: str) -> bool:
        if len(authorization) > 2048:
            return False
        try:
            scheme, encoded = authorization.split(" ", 1)
            if scheme.lower() != "basic":
                return False
            username, password = base64.b64decode(encoded, validate=True).decode("utf-8").split(":", 1)
            if len(password) > 256 or len(username) > 64:
                return False
        except (ValueError, UnicodeDecodeError, binascii.Error):
            return False
        digest = hashlib.scrypt(password.encode(), salt=self.salt, n=16384, r=8, p=1,
                                maxmem=33554432, dklen=32)
        password_ok = hmac.compare_digest(digest, self.digest)
        username_ok = hmac.compare_digest(username.encode(), self.username.encode())
        return password_ok and username_ok


def save_password(path: Path, username: str, password: str) -> None:
    write_private(path, json.dumps(password_record(username, password)) + "\n")
