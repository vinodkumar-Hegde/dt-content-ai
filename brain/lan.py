"""Password-protected HTTPS LAN gateway; no application database imports."""
from __future__ import annotations

import argparse
import asyncio
import ipaddress
import os
import posixpath
import ssl
import subprocess
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

from .lan_auth import PasswordAuth

ROOT = Path(__file__).resolve().parent.parent
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
PRIVATE_LANS = tuple(ipaddress.IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
HOP_HEADERS = {
    b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization",
    b"te", b"trailer", b"transfer-encoding", b"upgrade",
}
LOCAL_PATHS = (
    "/admin", "/api/admin", "/docs", "/redoc", "/openapi.json",
    "/debug", "/api/debug", "/api/teach/folder", "/api/reindex", "/api/train", "/api/sleep",
)
LOCAL_FILES = {"/static/admin.html", "/static/content.html", "/static/studio.html"}


def _url(value: str) -> httpx.URL:
    url = httpx.URL(value)
    if url.scheme not in {"http", "https"} or not url.host or url.userinfo or url.fragment:
        raise ValueError("Service URLs must use HTTP(S), without credentials or fragments.")
    return url


def _interface_address(interface: str, option: str) -> str:
    try:
        args = ["/usr/sbin/ipconfig", "getifaddr", interface] if option == "address" else [
            "/usr/sbin/ipconfig", "getoption", interface, "subnet_mask",
        ]
        return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("Cannot detect the LAN interface; set BRAIN_LAN_BIND and BRAIN_LAN_NETWORK.") from exc


@dataclass(frozen=True)
class Settings:
    bind: str
    port: int
    network: ipaddress.IPv4Network
    origin: str
    upstream: str
    certfile: str = ""
    keyfile: str = ""
    credentials_file: str = ""

    @classmethod
    def from_env(cls, *, require_files: bool = True) -> Settings:
        interface = os.environ.get("BRAIN_LAN_INTERFACE", "en0")
        bind = os.environ.get("BRAIN_LAN_BIND") or _interface_address(interface, "address")
        address = ipaddress.IPv4Address(bind)
        if not any(address in lan for lan in PRIVATE_LANS):
            raise ValueError("BRAIN_LAN_BIND must be the Mac's private LAN IPv4 address.")
        cidr = os.environ.get("BRAIN_LAN_NETWORK") or f"{bind}/{_interface_address(interface, 'mask')}"
        network = ipaddress.IPv4Network(cidr, strict=False)
        if not any(network.subnet_of(lan) for lan in PRIVATE_LANS) or network.prefixlen < 24 or address not in network:
            raise ValueError("BRAIN_LAN_NETWORK must be a private /24 or smaller containing BRAIN_LAN_BIND.")
        port = int(os.environ.get("BRAIN_LAN_PORT", "7743"))
        if not 1024 <= port <= 65535:
            raise ValueError("BRAIN_LAN_PORT must be between 1024 and 65535.")
        origin = os.environ.get("BRAIN_LAN_ORIGIN", f"https://{bind}:{port}").rstrip("/")
        parsed = _url(origin)
        if parsed.scheme != "https" or parsed.path not in {"", "/"} or parsed.query:
            raise ValueError("BRAIN_LAN_ORIGIN must be an HTTPS origin, without a path or query.")
        if (parsed.port or 443) != port:
            raise ValueError("BRAIN_LAN_ORIGIN must use BRAIN_LAN_PORT.")
        origin = str(parsed).rstrip("/")
        upstream = os.environ.get("BRAIN_LAN_UPSTREAM", "http://127.0.0.1:7700")
        up = _url(upstream)
        if up.host not in LOOPBACK_HOSTS or up.path not in {"", "/"} or up.query:
            raise ValueError("BRAIN_LAN_UPSTREAM must be a loopback HTTP(S) origin.")
        files = {}
        for name, default in (("CERTFILE", ".lan/server.crt"), ("KEYFILE", ".lan/server.key"),
                              ("CREDENTIALS_FILE", ".lan/credentials.json")):
            value = os.environ.get(f"BRAIN_LAN_{name}", str(ROOT / default))
            if not value or (require_files and not Path(value).expanduser().is_file()):
                raise ValueError(f"BRAIN_LAN_{name} is missing. Run ./run-lan.sh --setup first.")
            files[name.lower()] = str(Path(value).expanduser().resolve())
        return cls(bind, port, network, origin, upstream, **files)


def _headers(raw: list[tuple[bytes, bytes]], *, request: bool = False) -> list[tuple[bytes, bytes]]:
    blocked = HOP_HEADERS.copy()
    for key, value in raw:
        if key.lower() == b"connection":
            blocked.update(x.strip().lower() for x in value.split(b","))
    if request:
        blocked.update({b"host", b"forwarded", b"authorization", b"x-real-ip"})
    return [(k, v) for k, v in raw if k.lower() not in blocked and not (
        request and k.lower().startswith((b"x-forwarded-", b"x-auth-", b"x-authentik-", b"remote-"))
    )]


def _local_path(path: str) -> bool:
    for _ in range(4):
        decoded = unquote(path)
        if decoded == path:
            break
        path = decoded
    path = "/" + posixpath.normpath("/" + path.replace("\\", "/").lstrip("/")).lstrip("/")
    return path in LOCAL_FILES or any(path.startswith(p) for p in LOCAL_PATHS)


def create_app(settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> Starlette:
    """The injectable transport lets tests verify policy without any database access."""
    credentials = PasswordAuth.load(settings.credentials_file)
    failures: dict[str, deque[float]] = {}
    password_work = asyncio.Semaphore(4)

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(
            transport=transport, trust_env=False, follow_redirects=False,
            timeout=httpx.Timeout(connect=5, read=None, write=60, pool=10),
        ) as client:
            app.state.client = client
            yield

    async def proxy(request: Request):
        def deny(detail: str, status: int = 403):
            return JSONResponse({"detail": detail}, status_code=status, headers={"Cache-Control": "no-store"})

        try:
            peer = ipaddress.ip_address(request.client.host if request.client else "")
        except ValueError:
            return deny("Unknown network client.")
        if not (peer.is_loopback or peer in settings.network):
            return deny("Access is restricted to the configured office LAN.")
        authority = urlsplit(settings.origin).netloc.lower()
        if request.url.scheme != "https" or request.headers.get("host", "").lower() != authority:
            return deny("Use the configured office HTTPS address.", 400)
        path = request.url.path
        if _local_path(path):
            return deny("This endpoint is available only through localhost on the Mac.")
        origin = request.headers.get("origin")
        if origin is not None and origin != settings.origin:
            return deny("Cross-origin requests are not allowed.")
        if request.headers.get("sec-fetch-site") == "cross-site" and path != "/":
            return deny("Cross-site requests are not allowed.")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin != settings.origin:
            return deny("An exact same-origin Origin header is required for changes.")

        authorization = request.headers.get("authorization", "")
        if not authorization:
            result = deny("Enter the LAN username and password.", 401)
            result.headers["WWW-Authenticate"] = 'Basic realm="DocTutorials LAN", charset="UTF-8"'
            return result
        async with password_work:
            recent = failures.setdefault(str(peer), deque())
            now = time.monotonic()
            while recent and recent[0] <= now - 60:
                recent.popleft()
            if len(recent) >= 8:
                result = deny("Too many incorrect login attempts. Try again shortly.", 429)
                result.headers["Retry-After"] = str(max(1, int(60 - (now - recent[0])) + 1))
                return result
            if not await asyncio.to_thread(credentials.verify, authorization):
                recent.append(time.monotonic())
                result = deny("Incorrect LAN username or password.", 401)
                result.headers["WWW-Authenticate"] = 'Basic realm="DocTutorials LAN", charset="UTF-8"'
                return result
            failures.pop(str(peer), None)

        client = request.app.state.client
        forwarded = {"x-forwarded-for": str(peer), "x-forwarded-host": authority,
                     "x-forwarded-proto": "https", "x-forwarded-uri": request.url.path + (
                         "?" + request.url.query if request.url.query else ""),
                     "x-forwarded-method": request.method}
        upstream = httpx.URL(settings.upstream).copy_with(raw_path=request.scope["raw_path"] + (
            b"?" + request.scope["query_string"] if request.scope.get("query_string") else b""))
        headers = _headers(list(request.headers.raw), request=True)
        headers.append((b"host", authority.encode("ascii")))
        # Preserve the real peer so the existing backend's local-admin guard
        # cannot mistake a proxied LAN request for a localhost administrator.
        headers.extend((k.encode(), v.encode()) for k, v in forwarded.items())
        try:
            response = await client.send(httpx.Request(
                request.method, upstream, headers=headers, content=request.stream(),
            ), stream=True)
        except httpx.HTTPError:
            return deny("The local application is unavailable. Start ./run.sh on the Mac.", 502)

        async def body():
            try:
                async for chunk in response.aiter_raw():
                    yield chunk
            finally:
                await response.aclose()

        result = StreamingResponse(body(), status_code=response.status_code)
        result.raw_headers = _headers(list(response.headers.raw))
        location = result.headers.get("location", "")
        if location:
            target, internal = urlsplit(location), urlsplit(settings.upstream)
            if target.hostname == internal.hostname and target.port == internal.port:
                result.headers["location"] = settings.origin + (target.path or "/") + (
                    "?" + target.query if target.query else "") + ("#" + target.fragment if target.fragment else "")
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["X-Accel-Buffering"] = "no"
        return result

    return Starlette(routes=[Route("/{path:path}", proxy, methods=[
        "GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS",
    ])], lifespan=lifespan)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate configuration and TLS files without listening.")
    operations = parser.add_mutually_exclusive_group()
    operations.add_argument("--setup", action="store_true", help="Create local HTTPS files and a generated password.")
    operations.add_argument("--password", action="store_true", help="Set a new password privately, then restart the gateway.")
    parser.add_argument("--generate-password", action="store_true", help="Generate and save the replacement password privately.")
    parser.add_argument("--username", default="employee", help="Login username for setup/password changes (default: employee).")
    args = parser.parse_args()
    if args.check and (args.setup or args.password):
        parser.error("--check cannot be combined with --setup or --password")
    try:
        settings = Settings.from_env(require_files=not (args.setup or args.password))
        from .lan_setup import ensure_certificate, setup
        if args.setup or args.password:
            setup(settings, username=args.username, generated=args.setup or args.generate_password,
                  password_only=args.password)
            return
        if not args.check:
            ensure_certificate(settings)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(settings.certfile, settings.keyfile)
        app = create_app(settings)
    except (ValueError, OSError, ssl.SSLError, httpx.InvalidURL) as exc:
        raise SystemExit(f"LAN gateway configuration error: {exc}") from exc
    print(f"Office LAN gateway: {settings.origin}\nBind: {settings.bind}:{settings.port}; allowed LAN: {settings.network}")
    print(f"Backend remains private: {settings.upstream}\nA LAN username and password are required for every request.")
    if args.check:
        print("Configuration, password hash and TLS key loading passed. Employee devices must trust .lan/ca.crt.")
        return
    import uvicorn
    uvicorn.run(app, host=settings.bind, port=settings.port, proxy_headers=False,
                ssl_certfile=settings.certfile, ssl_keyfile=settings.keyfile,
                access_log=False, server_header=False)


if __name__ == "__main__":
    main()
