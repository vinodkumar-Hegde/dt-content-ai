"""Opt-in real LAN/TLS transport check with fixtures, never the application DB.

Run: BRAIN_TEST_LAN=1 uv run --frozen python -m unittest discover -s tests -v
It creates a temporary, explicitly trusted test certificate without installing it.
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import hashlib
import ipaddress
import os
import secrets
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from brain.lan import Settings, create_app
from brain.lan_auth import save_password
from brain.lan_setup import ensure_certificate


class RunningServer:
    def __init__(self, app, host, *, cert=None, key=None, proxy_headers=False):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind((host, 0))
        self.socket.listen(128)
        self.port = self.socket.getsockname()[1]
        config = uvicorn.Config(app, host=host, port=self.port, log_level="critical", access_log=False,
                                proxy_headers=proxy_headers, ssl_certfile=cert, ssl_keyfile=key)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.socket]}, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 5
        while not self.server.started and self.thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        if not self.server.started:
            self.__exit__(None, None, None)
            raise RuntimeError("Fixture server failed to start")
        return self

    def __exit__(self, *args):
        self.server.should_exit = True
        self.thread.join(5)
        self.socket.close()
        if self.thread.is_alive():
            raise RuntimeError("Fixture server did not stop")


@unittest.skipUnless(os.environ.get("BRAIN_TEST_LAN") == "1", "opt-in LAN fixture: set BRAIN_TEST_LAN=1")
class TransportTests(unittest.TestCase):
    def test_real_https_auth_streaming_and_transfers_on_lan_interface(self):
        interface = os.environ.get("BRAIN_LAN_INTERFACE", "en0")
        lan_ip = subprocess.check_output(["/usr/sbin/ipconfig", "getifaddr", interface], text=True).strip()
        mask = subprocess.check_output(["/usr/sbin/ipconfig", "getoption", interface, "subnet_mask"], text=True).strip()
        network = ipaddress.ip_network(f"{lan_ip}/{mask}", strict=False)
        password = secrets.token_urlsafe(32)
        fixture_bytes = bytes(range(256)) * 1024
        compressed = gzip.compress(fixture_bytes)

        async def fixture(request):
            path = request.url.path
            if path == "/api/events":
                async def events():
                    yield b"retry: 2000\n\n"
                    await asyncio.sleep(2)
                    yield b"data: fixture\n\n"
                return StreamingResponse(events(), media_type="text/event-stream")
            if path == "/upload":
                body = await request.body()
                return JSONResponse({"size": len(body), "sha256": hashlib.sha256(body).hexdigest()})
            if path == "/download":
                return Response(fixture_bytes[:64], status_code=206, headers={
                    "Content-Range": f"bytes 0-63/{len(fixture_bytes)}",
                    "Content-Disposition": 'attachment; filename="fixture.bin"',
                })
            if path == "/compressed":
                return Response(compressed, headers={"Content-Encoding": "gzip"})
            if path == "/redirect":
                return Response(status_code=307, headers={"Location": str(request.base_url) + "target/"})
            return JSONResponse({"fixture": True, "peer": request.client.host, "path": path,
                                 "password_forwarded": "authorization" in request.headers})

        fixture_app = Starlette(routes=[Route("/{path:path}", fixture, methods=["GET", "POST"])])
        with tempfile.TemporaryDirectory(prefix="brain-lan-tls-fixture-") as directory:
            directory = Path(directory)
            cert, key, ca = (directory / name for name in ("server.crt", "server.key", "ca.crt"))
            credentials = directory / "credentials.json"
            save_password(credentials, "employee", password)
            with RunningServer(fixture_app, "127.0.0.1", proxy_headers=True) as backend:
                upstream = f"http://127.0.0.1:{backend.port}"
                # Reserve an ephemeral LAN port before constructing the exact HTTPS origin.
                gateway = RunningServer(Starlette(), lan_ip, cert=str(cert), key=str(key))
                origin = f"https://{lan_ip}:{gateway.port}"
                settings = Settings(lan_ip, gateway.port, network, origin, upstream,
                                    certfile=str(cert), keyfile=str(key), credentials_file=str(credentials))
                with patch("brain.lan_setup.PRIVATE", directory):
                    ensure_certificate(settings)
                    before = cert.read_bytes()
                    ensure_certificate(settings)
                    self.assertEqual(cert.read_bytes(), before, "Repeated setup must preserve a valid certificate")
                gateway.server.config.app = create_app(settings)
                with gateway:
                    context = ssl.create_default_context(cafile=str(ca))
                    with httpx.Client(verify=context, trust_env=False, timeout=10, follow_redirects=False) as client:
                        headers = {"Authorization": "Basic " + base64.b64encode(("employee:" + password).encode()).decode()}
                        self.assertEqual(client.get(origin + "/").status_code, 401)
                        response = client.get(origin + "/api/state", headers=headers)
                        self.assertEqual(response.status_code, 200)
                        self.assertTrue(response.json()["fixture"])
                        self.assertFalse(response.json()["password_forwarded"])
                        tls = response.extensions["network_stream"].get_extra_info("ssl_object")
                        self.assertIn(tls.version(), {"TLSv1.2", "TLSv1.3"})
                        response = client.get(origin + "/peer", headers={**headers, "X-Forwarded-For": "127.0.0.1"})
                        self.assertEqual(response.json()["peer"], lan_ip)
                        for path in ("/admin", "/api/admin/jobs", "/docs", "/openapi.json", "/api/teach/folder", "//admin"):
                            with self.subTest(path=path):
                                self.assertEqual(client.get(origin + path, headers=headers).status_code, 403)
                        response = client.post(origin + "/upload", headers={**headers, "Origin": origin}, content=fixture_bytes)
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.json()["size"], len(fixture_bytes))
                        self.assertEqual(response.json()["sha256"], hashlib.sha256(fixture_bytes).hexdigest())
                        response = client.post(origin + "/upload", headers={**headers, "Origin": "https://untrusted.example"}, content=b"blocked")
                        self.assertEqual(response.status_code, 403)
                        response = client.get(origin + "/download", headers={**headers, "Range": "bytes=0-63"})
                        self.assertEqual(response.status_code, 206)
                        self.assertEqual(response.content, fixture_bytes[:64])
                        self.assertEqual(response.headers["content-range"], f"bytes 0-63/{len(fixture_bytes)}")
                        with client.stream("GET", origin + "/compressed", headers=headers) as response:
                            self.assertEqual(b"".join(response.iter_raw()), compressed)
                        started = time.monotonic()
                        with client.stream("GET", origin + "/api/events", headers=headers) as response:
                            self.assertEqual(next(response.iter_raw()), b"retry: 2000\n\n")
                            self.assertLess(time.monotonic() - started, 1.5, "SSE must not buffer the delayed second frame")
                        response = client.get(origin + "/redirect", headers=headers)
                        self.assertEqual(response.headers["location"], origin + "/target/")
                        wrong = "Basic " + base64.b64encode(b"employee:incorrect").decode()
                        self.assertEqual(client.get(origin + "/", headers={"Authorization": wrong}).status_code, 401)
                    # The fixture certificate must fail normal system trust.
                    with self.assertRaisesRegex(httpx.ConnectError, "CERTIFICATE_VERIFY_FAILED"):
                        httpx.get(origin + "/", trust_env=False, timeout=5)
        self.assertFalse(directory.exists(), "Test keys and certificates must be removed")
