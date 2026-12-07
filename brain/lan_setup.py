"""Provision a private LAN certificate authority and one local password."""
from __future__ import annotations

import getpass
import ipaddress
import os
import secrets
import ssl
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from .lan_auth import PasswordAuth, save_password, write_private

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / ".lan"


def _openssl(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(["/usr/bin/openssl", *args], capture_output=True, text=True)
    if check and result.returncode:
        raise ValueError("Local certificate setup failed. Check that OpenSSL is available and the certificate files are valid.")
    return result


def ensure_certificate(settings, *, force: bool = False) -> None:
    """Manage only the local default certificate; never replace custom keys."""
    cert, key = Path(settings.certfile), Path(settings.keyfile)
    if (cert, key) != (PRIVATE / "server.crt", PRIVATE / "server.key"):
        if not cert.is_file() or not key.is_file():
            raise ValueError("Custom TLS certificate/key files are missing. Remove the overrides to use local HTTPS.")
        return
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    PRIVATE.chmod(0o700)
    ca, ca_key, metadata = PRIVATE / "ca.crt", PRIVATE / "ca.key", PRIVATE / "certificate-host"
    hostname = urlsplit(settings.origin).hostname
    if not hostname:
        raise ValueError("Missing LAN HTTPS hostname.")
    if ca.exists() != ca_key.exists():
        raise ValueError("The local CA is incomplete. Restore .lan/ca.crt and .lan/ca.key together.")
    if ca.exists() and _openssl("x509", "-in", str(ca), "-checkend", "86400", "-noout", check=False).returncode:
        raise ValueError("The local CA has expired or is invalid; replace it and update device trust before starting.")
    valid = cert.is_file() and key.is_file() and metadata.is_file() and metadata.read_text().strip() == hostname
    if valid and not force and _openssl("x509", "-in", str(cert), "-checkend", "86400", "-noout", check=False).returncode == 0:
        return
    with tempfile.TemporaryDirectory(prefix="cert-", dir=PRIVATE) as work:
        work = Path(work)
        if not ca.exists():
            ca_config = work / "ca.cnf"
            ca_config.write_text("[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ca\n[dn]\nCN=DocTutorials LAN Root "
                                 + secrets.token_hex(4) + "\n[ca]\nbasicConstraints=critical,CA:TRUE,pathlen:0\n"
                                 "keyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n")
            _openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(work / "ca.key"))
            _openssl("req", "-new", "-x509", "-sha256", "-days", "3650", "-key", str(work / "ca.key"),
                     "-config", str(ca_config), "-out", str(work / "ca.crt"))
            write_private(ca_key, (work / "ca.key").read_text())
            write_private(ca, (work / "ca.crt").read_text())
        try:
            ipaddress.ip_address(hostname)
            san = "IP:" + hostname
        except ValueError:
            san = "DNS:" + hostname
        extension = work / "server.cnf"
        extension.write_text("[req]\nprompt=no\ndistinguished_name=dn\n[dn]\nCN=" + hostname + "\n"
                             "[server]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                             "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n"
                             "extendedKeyUsage=serverAuth\nsubjectAltName=" + san + ",DNS:localhost,IP:127.0.0.1\n")
        _openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(work / "server.key"))
        _openssl("req", "-new", "-sha256", "-key", str(work / "server.key"), "-config", str(extension),
                 "-out", str(work / "server.csr"))
        _openssl("x509", "-req", "-in", str(work / "server.csr"), "-CA", str(ca), "-CAkey", str(ca_key),
                 "-set_serial", "0x" + secrets.token_hex(16), "-days", "365", "-sha256",
                 "-extfile", str(extension), "-extensions", "server", "-out", str(work / "server.crt"))
        write_private(key, (work / "server.key").read_text())
        write_private(cert, (work / "server.crt").read_text())
        write_private(metadata, hostname + "\n")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)


def configure_password(settings, *, username: str, generated: bool, replace: bool = False) -> None:
    credentials = Path(settings.credentials_file)
    if credentials.exists() and not replace:
        PasswordAuth.load(credentials)
        return
    if generated:
        password = secrets.token_urlsafe(24)
    else:
        password = getpass.getpass("New LAN password (at least 12 characters): ")
        if password != getpass.getpass("Repeat LAN password: "):
            raise ValueError("The passwords do not match.")
    save_password(credentials, username, password)
    login = credentials.parent / "login.txt"
    if generated:
        write_private(login, "Username: " + username + "\nPassword: " + password + "\n")
        print(f"Generated login saved privately: {login}")
    else:
        login.unlink(missing_ok=True)
        print("Password updated. Restart the LAN gateway to apply it.")


def setup(settings, *, username: str = "employee", generated: bool = True, password_only: bool = False) -> None:
    if not password_only:
        ensure_certificate(settings)
        env = Path(os.environ.get("BRAIN_LAN_ENV_FILE", str(ROOT / ".env.lan")))
        if not env.exists():
            write_private(env, "# Private LAN gateway configuration.\nBRAIN_LAN_INTERFACE="
                          + os.environ.get("BRAIN_LAN_INTERFACE", "en0")
                          + f"\nBRAIN_LAN_NETWORK={settings.network}\nBRAIN_LAN_PORT={settings.port}\n")
    configure_password(settings, username=username, generated=generated, replace=password_only)
    print(f"LAN URL: {settings.origin}\nUsername: {PasswordAuth.load(settings.credentials_file).username}")
    if not password_only:
        print(f"Trust the public CA on employee devices: {PRIVATE / 'ca.crt'}\nKeep all .key files private.")
