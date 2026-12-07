"""Network and password boundary tests; no application/database imports."""
from __future__ import annotations

import base64
import ipaddress
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from starlette.testclient import TestClient

from brain.lan import Settings, _local_path, create_app
from brain.lan_auth import PasswordAuth, password_record, save_password

TEST_PASSWORD = "Example test password 123!"


def basic(username="employee", password=TEST_PASSWORD):
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


class Chunks(httpx.AsyncByteStream):
    def __init__(self, *chunks):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


class GatewayTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        credentials = Path(directory.name) / "credentials.json"
        save_password(credentials, "employee", TEST_PASSWORD)
        self.settings = Settings(
            "172.18.26.46", 7743, ipaddress.IPv4Network("172.18.26.0/24"),
            "https://tutor.office.test:7743", "http://127.0.0.1:7700",
            credentials_file=str(credentials),
        )
        self.calls = []
        self.upstream_error = False

        async def service(request):
            self.calls.append(request)
            if self.upstream_error:
                raise httpx.ConnectError("test backend outage", request=request)
            if request.url.path == "/api/events":
                return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                      stream=Chunks(b"retry: 2000\n\n", b"data: test\n\n"))
            if request.url.path == "/download":
                return httpx.Response(206, headers={
                    "content-range": "bytes 0-3/8", "content-length": "4",
                    "content-disposition": 'attachment; filename="sample.bin"',
                }, stream=Chunks(b"\x00\x01\x02\x03"))
            if request.url.path in {"/redirect", "/secure-redirect"}:
                scheme = "https" if request.url.path == "/secure-redirect" else "http"
                return httpx.Response(307, headers={"location": scheme + "://127.0.0.1:7700/target/"}, stream=Chunks())
            if request.url.path == "/cookies":
                return httpx.Response(200, headers=[
                    ("set-cookie", "one=1; Secure; HttpOnly; SameSite=Strict"),
                    ("set-cookie", "two=2; Secure; HttpOnly; SameSite=Lax"),
                ], stream=Chunks(b"ok"))
            body = await request.aread()
            return httpx.Response(200, stream=Chunks(body or b"app"))

        self.transport = httpx.MockTransport(service)
        self.client = self.make_client()
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def make_client(self, peer="172.18.26.50", settings=None):
        settings = settings or self.settings
        return TestClient(create_app(settings, transport=self.transport), base_url=settings.origin,
                          client=(peer, 45000), follow_redirects=False)

    def authorized(self, **extra):
        return {"Authorization": basic(), **extra}

    def test_authorized_employee_can_open_ui_without_cors_headers(self):
        response = self.client.get("/", headers=self.authorized())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"app")
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_anonymous_request_is_not_forwarded_to_app(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Basic", response.headers["www-authenticate"])
        self.assertFalse(self.calls)

    def test_incorrect_password_and_username_are_rejected(self):
        for username, password in (("employee", "incorrect"), ("unknown", TEST_PASSWORD)):
            with self.subTest(username=username):
                response = self.client.get("/", headers={"Authorization": basic(username, password)})
                self.assertEqual(response.status_code, 401)
        self.assertFalse(self.calls)

    def test_malformed_authorization_is_rejected(self):
        for header in ("Bearer token", "Basic !!!", "Basic " + "a" * 2050, "Basic bm9jb2xvbg=="):
            with self.subTest(header=header[:24]):
                self.assertEqual(self.client.get("/", headers={"Authorization": header}).status_code, 401)
        self.assertFalse(self.calls)

    def test_incorrect_password_attempts_are_rate_limited_and_expire(self):
        with patch("brain.lan.time") as clock:
            clock.monotonic.return_value = 1000.0
            for _ in range(8):
                self.assertEqual(self.client.get("/", headers={"Authorization": basic(password="wrong")}).status_code, 401)
            response = self.client.get("/", headers=self.authorized())
            self.assertEqual(response.status_code, 429)
            self.assertIn("retry-after", response.headers)
            clock.monotonic.return_value = 1061.0
            self.assertEqual(self.client.get("/", headers=self.authorized()).status_code, 200)

    def test_backend_outage_returns_gateway_error(self):
        self.upstream_error = True
        self.assertEqual(self.client.get("/", headers=self.authorized()).status_code, 502)

    def test_outside_subnet_cannot_spoof_forwarded_address(self):
        for peer in ("172.18.27.50", "203.0.113.25", "::ffff:172.18.26.50"):
            with self.subTest(peer=peer), self.make_client(peer) as client:
                response = client.get("/", headers=self.authorized(**{"X-Forwarded-For": "172.18.26.50"}))
                self.assertEqual(response.status_code, 403)
        self.assertFalse(self.calls)

    def test_wrong_host_and_http_are_rejected_before_auth(self):
        self.assertEqual(self.client.get("/", headers={"Host": "evil.example"}).status_code, 400)
        self.assertEqual(self.client.get("http://tutor.office.test:7743/").status_code, 400)
        self.assertFalse(self.calls)

    def test_cross_origin_and_null_origin_are_rejected(self):
        for origin in ("https://untrusted.test", "null", "http://tutor.office.test:7743"):
            with self.subTest(origin=origin):
                response = self.client.get("/api/state", headers=self.authorized(Origin=origin))
                self.assertEqual(response.status_code, 403)
                self.assertNotIn("access-control-allow-origin", response.headers)
        self.assertFalse(self.calls)

    def test_unsafe_requests_require_exact_origin(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                response = self.client.request(method, "/echo", headers=self.authorized(), content=b"must not write")
                self.assertEqual(response.status_code, 403)
        self.assertFalse(self.calls)

    def test_upload_body_query_and_content_type_are_preserved(self):
        response = self.client.post("/echo?name=a%20b", headers=self.authorized(Origin=self.settings.origin),
                                    files={"file": ("sample.txt", b"example upload\x00", "text/plain")})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"example upload\x00", response.content)
        upstream = self.calls[-1]
        self.assertEqual(upstream.headers["host"], "tutor.office.test:7743")
        self.assertEqual(upstream.url.query, b"name=a%20b")
        self.assertTrue(upstream.headers["content-type"].startswith("multipart/form-data; boundary="))

    def test_real_client_address_replaces_spoofed_identity_and_forwarded_headers(self):
        response = self.client.get("/", headers=self.authorized(**{
            "X-Forwarded-For": "127.0.0.1", "Forwarded": "for=127.0.0.1", "X-Real-IP": "127.0.0.1",
            "X-Auth-Request-User": "administrator",
        }))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.calls[0].headers["x-forwarded-for"], "172.18.26.50")
        upstream = self.calls[-1]
        self.assertEqual(upstream.headers["x-forwarded-for"], "172.18.26.50")
        self.assertNotIn("forwarded", upstream.headers)
        self.assertNotIn("x-real-ip", upstream.headers)
        self.assertNotIn("x-auth-request-user", upstream.headers)
        self.assertNotIn("authorization", upstream.headers)

    def test_admin_debug_and_host_file_access_are_local_only(self):
        paths = ("/admin", "/api/admin/jobs", "/docs", "/redoc", "/openapi.json",
                 "/api/teach/folder", "/api/reindex", "/api/train", "/api/sleep",
                 "/static/admin.html", "/static/studio.html", "/static/content.html",
                 "//admin", "/%61dmin", "/api%2fadmin/jobs", "/api%252fadmin/jobs")
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(self.settings.origin + path, headers=self.authorized()).status_code, 403)
        self.assertFalse(self.calls)

    def test_path_normalization_does_not_bypass_admin_guard(self):
        for path in ("/x/../admin", "//api//admin/jobs", "/%252561dmin", "/static/x/../admin.html", "/api\\admin"):
            with self.subTest(path=path):
                self.assertTrue(_local_path(path))

    def test_cross_site_api_fetch_is_rejected(self):
        response = self.client.get("/api/state", headers=self.authorized(**{"Sec-Fetch-Site": "cross-site"}))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.calls)

    def test_events_preserve_content_and_stream_type(self):
        response = self.client.get("/api/events", headers=self.authorized())
        self.assertEqual(response.content, b"retry: 2000\n\ndata: test\n\n")
        self.assertEqual(response.headers["content-type"], "text/event-stream")
        self.assertEqual(response.headers["x-accel-buffering"], "no")

    def test_download_preserves_binary_bytes_and_range_headers(self):
        response = self.client.get("/download", headers=self.authorized(Range="bytes=0-3"))
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, b"\x00\x01\x02\x03")
        self.assertEqual(response.headers["content-range"], "bytes 0-3/8")
        self.assertIn('filename="sample.bin"', response.headers["content-disposition"])

    def test_application_secure_cookie_flags_are_preserved(self):
        response = self.client.get("/cookies", headers=self.authorized())
        cookies = response.headers.get_list("set-cookie")
        self.assertEqual(len(cookies), 2)
        self.assertTrue(all("Secure" in cookie and "HttpOnly" in cookie and "SameSite=" in cookie for cookie in cookies))

    def test_shared_upstream_client_does_not_reuse_application_cookies(self):
        self.client.get("/cookies", headers=self.authorized())
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/", headers=self.authorized()).status_code, 200)
        self.assertNotIn("cookie", self.calls[-1].headers)

    def test_upstream_redirect_uses_public_https_origin(self):
        for path in ("/redirect", "/secure-redirect"):
            with self.subTest(path=path):
                response = self.client.get(path, headers=self.authorized())
                self.assertEqual(response.headers["location"], self.settings.origin + "/target/")

    def test_application_cookie_does_not_bypass_password(self):
        response = self.client.get("/", headers={"Cookie": "office_session=allowed"})
        self.assertEqual(response.status_code, 401)
        self.assertFalse(self.calls)


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        cert = Path(directory.name) / "cert.pem"
        key = Path(directory.name) / "key.pem"
        cert.touch()
        key.touch()
        credentials = Path(directory.name) / "credentials.json"
        save_password(credentials, "employee", TEST_PASSWORD)
        self.env = {
            "BRAIN_LAN_BIND": "172.18.26.46", "BRAIN_LAN_NETWORK": "172.18.26.0/24",
            "BRAIN_LAN_CERTFILE": str(cert), "BRAIN_LAN_KEYFILE": str(key),
            "BRAIN_LAN_CREDENTIALS_FILE": str(credentials),
        }

    def load(self, **updates):
        with patch.dict(os.environ, {**self.env, **updates}, clear=True):
            return Settings.from_env()

    def test_explicit_configuration_and_default_same_origin_ip(self):
        settings = self.load()
        self.assertEqual(settings.origin, "https://172.18.26.46:7743")
        self.assertEqual(settings.upstream, "http://127.0.0.1:7700")

    def test_dhcp_address_and_mask_are_detected_without_external_connection(self):
        with patch.dict(os.environ, {k: v for k, v in self.env.items() if k not in {
            "BRAIN_LAN_BIND", "BRAIN_LAN_NETWORK",
        }}, clear=True), patch("brain.lan._interface_address", side_effect=["172.18.26.47", "255.255.255.0"]):
            settings = Settings.from_env()
        self.assertEqual(settings.bind, "172.18.26.47")
        self.assertEqual(str(settings.network), "172.18.26.0/24")

    def test_missing_password_file_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "BRAIN_LAN_CREDENTIALS_FILE"):
            self.load(BRAIN_LAN_CREDENTIALS_FILE="")

    def test_public_binding_wide_subnet_and_remote_database_upstream_are_rejected(self):
        invalid = ({"BRAIN_LAN_BIND": "0.0.0.0"}, {"BRAIN_LAN_BIND": "8.8.8.8"},
                   {"BRAIN_LAN_BIND": "0.0.0.0", "BRAIN_LAN_NETWORK": "0.0.0.0/24"},
                   {"BRAIN_LAN_BIND": "198.18.0.1", "BRAIN_LAN_NETWORK": "198.18.0.0/24"},
                   {"BRAIN_LAN_NETWORK": "0.0.0.0/0"}, {"BRAIN_LAN_NETWORK": "172.18.26.0/16"},
                   {"BRAIN_LAN_NETWORK": "172.18.27.0/24"}, {"BRAIN_LAN_UPSTREAM": "http://172.18.26.46:5432"},
                   {"BRAIN_LAN_UPSTREAM": "http://127.0.0.1:7700/prefix"},
                   {"BRAIN_LAN_ORIGIN": "http://172.18.26.46:7743"},
                   {"BRAIN_LAN_ORIGIN": "https://172.18.26.46:7744"},
                   {"BRAIN_LAN_ORIGIN": "https://employee:password@172.18.26.46:7743"})
        for config in invalid:
            with self.subTest(config=config), self.assertRaises(ValueError):
                self.load(**config)

    def test_certificate_files_are_required(self):
        with self.assertRaisesRegex(ValueError, "BRAIN_LAN_CERTFILE"):
            self.load(BRAIN_LAN_CERTFILE="")


class PasswordTests(unittest.TestCase):
    def test_salted_hash_and_verification(self):
        first = password_record("employee", TEST_PASSWORD)
        second = password_record("employee", TEST_PASSWORD)
        self.assertNotEqual(first["salt"], second["salt"])
        self.assertNotEqual(first["digest"], second["digest"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials.json"
            save_password(path, "employee", TEST_PASSWORD)
            self.assertNotIn(TEST_PASSWORD, path.read_text())
            self.assertTrue(PasswordAuth.load(path).verify(basic()))
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "chmod 600"):
                PasswordAuth.load(path)

    def test_weak_password_and_ambiguous_username_are_rejected(self):
        for username, password in (("employee", "short"), ("user:name", TEST_PASSWORD)):
            with self.subTest(username=username), self.assertRaises(ValueError):
                password_record(username, password)


if __name__ == "__main__":
    unittest.main()
