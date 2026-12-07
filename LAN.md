# Password access on the office LAN

Open **https://172.18.26.46:7743** and enter the username/password when the
browser prompts. The username is **employee**. The generated password is stored
only in the private local file `.lan/login.txt`; it is not embedded in frontend
code or environment variables.

Employee devices must first trust the public certificate `.lan/ca.crt`. Do not
bypass a certificate warning. Office SSO and externally issued certificates are
not required for this setup.

## Start

The existing application is already running. To start it when stopped:

```sh
./run.sh
```

In a second terminal, run the following. Setup is needed only once and preserves
an existing password when repeated:

```sh
./run-lan.sh --setup
./run-lan.sh --check
./run-lan.sh
```

`./run-ipad.sh` is an alias for the same gateway. Stop a foreground gateway with
Ctrl-C. The Mac must remain awake and connected to the office network.

To choose your own password, enter it privately in the terminal, then restart
only the gateway:

```sh
./run-lan.sh --password
```

Passwords must contain at least 12 characters. The browser may cache Basic Auth
credentials; use a private window and close it when finished. Everyone given the
shared password has the same app access. Administration remains local to the Mac.
After recording the generated password securely, `.lan/login.txt` can be deleted;
the server uses only the salted password hash in `.lan/credentials.json`.

## Trust the public certificate once per device

Transfer **only `.lan/ca.crt`**, for example using AirDrop or a trusted office file
share. Never share `.key` files or `credentials.json`.

- **Mac:** open `ca.crt` in Keychain Access, add it to the login keychain, then open
  the imported `DocTutorials LAN Root` certificate and set its SSL trust to
  Always Trust. Reopen the browser if necessary.
- **iPhone/iPad:** install the certificate profile, then enable full trust under
  Settings > General > About > Certificate Trust Settings. See
  [Apple's instructions](https://support.apple.com/en-us/102390).
- **Windows:** import it into the current user's Trusted Root Certification
  Authorities store, then reopen the browser.

The server certificate contains the LAN IP and is signed by this private local
CA. Camera, microphone and service workers require trusted HTTPS. See
[MDN secure contexts](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts).
Certificate verification remains enabled; do not use insecure browser flags or
`curl -k` to work around trust errors.

## What is running

| Component | Framework / listener |
| --- | --- |
| Frontend | Plain HTML/CSS/JavaScript, served by FastAPI on `127.0.0.1:7700` |
| Backend | FastAPI/Uvicorn, the same `127.0.0.1:7700` process |
| LAN gateway | Password-protected HTTPS on `172.18.26.46:7743` |
| Ollama | `127.0.0.1:11434`, private to the Mac |
| Database | Existing SQLite files; no database network listener |

The browser uses the gateway for both UI and API. Existing browser URLs such as
`/api/state`, `/api/events`, `/static/app.js` and `/media/...` already use the same
origin, so no browser localhost URL replacement or CORS wildcard is needed.
Remaining localhost references are server-side Ollama calls, local scripts or
secure-context checks. No Docker Compose or reverse-proxy configuration existed
in this project before the gateway was added.

Only the private LAN interface and configured `172.18.26.0/24` subnet are allowed.
The gateway checks the exact HTTPS host and browser Origin; changes require the
same-origin Origin header. Every request requires a valid password. Eight
incorrect attempts from one address within a minute cause a temporary rate limit.
Passwords are checked against a salted scrypt hash, and the Authorization header
is stripped before forwarding to the app.

The gateway blocks `/admin`, `/api/admin...`, their static HTML files, `/docs`,
`/redoc`, `/openapi.json`, debug paths, host-folder ingestion and maintenance
endpoints (`/api/train`, `/api/reindex`, `/api/sleep`). Local administration still
opens at `http://localhost:7700/admin`. Existing application cookies and their
Secure/HttpOnly/SameSite flags are preserved.

Uploads, downloads, Range requests, compressed responses, EventSource/SSE and
NDJSON stream through the gateway. No WebSockets are used by this application.
No Ollama, database, Redis, debugger or admin listener is exposed to the LAN.
The gateway never imports the app, starts its background jobs or opens SQLite.
No schema or existing records were changed by this work, and the backend was not
restarted. No port forwarding, tunnel, public hosting or Git push was used.

## Configuration and DHCP

`.env.lan` contains server-only settings and is excluded from Git, as is `.lan/`.
`lan.env.example` lists the supported overrides:

| Variable | Default / purpose |
| --- | --- |
| `BRAIN_LAN_INTERFACE` | `en0`; detect the current DHCP IPv4 address |
| `BRAIN_LAN_NETWORK` | Setup pins `172.18.26.0/24` as the allowed office subnet |
| `BRAIN_LAN_PORT` | `7743` |
| `BRAIN_LAN_BIND` | Optional explicit private LAN listening address |
| `BRAIN_LAN_ORIGIN` | Optional exact HTTPS origin; otherwise the detected IP and port |
| `BRAIN_LAN_UPSTREAM` | `http://127.0.0.1:7700`; must stay on loopback |
| `BRAIN_LAN_CERTFILE` | `.lan/server.crt` |
| `BRAIN_LAN_KEYFILE` | `.lan/server.key` |
| `BRAIN_LAN_CREDENTIALS_FILE` | `.lan/credentials.json` |
| `BRAIN_LAN_ENV_FILE` | Optional path to another launcher configuration file |

After DHCP changes the IP, restart the gateway and share its newly printed URL.
It renews its managed server certificate for the new address using the same CA;
employee devices keep their existing CA trust. Keep the office subnet pinned.
The listening address and network must be private; wildcard/public binds and
networks larger than /24 are rejected. An office DHCP reservation is useful but
not required.

Local secrets and keys use owner-only permissions. Back up the CA key privately
if device trust should survive moving this app to another Mac. The setup uses the
existing Python dependencies and macOS OpenSSL; no package installation is needed.

## Verification and remaining device test

Run the policy/password tests:

```sh
uv run --frozen python -m unittest discover -s tests -v
```

Include the opt-in real LAN/TLS fixture:

```sh
BRAIN_TEST_LAN=1 uv run --frozen python -m unittest discover -s tests -v
```

The fixture uses temporary credentials and certificates on an ephemeral LAN
port, then removes them. It never opens the application database or modifies
system certificate trust.

All 31 tests passed with the real LAN/TLS fixture enabled.

On this Mac, the following passed: password and certificate configuration;
unauthenticated/incorrect-password rejection; authenticated HTTPS requests to
the actual UI, static assets, service worker and APIs; Ollama health; SSE; static
Range downloads; upload validation without submitting a file; denied cross-origin
changes; and blocked admin/debug/host-folder routes. Certificate chain and
hostname verification were enabled, with TLS 1.3 negotiated. The original
localhost app remains healthy.

The fixture also checked a 262144-byte upload with matching SHA-256, binary Range
downloads, compressed transfer integrity, unbuffered SSE, redirects, trusted peer
handling, cookie preservation and password rate limiting. Python and shell
syntax checks passed. There is no separate frontend build step.

**A second physical device has not been tested.** From another laptop or mobile:

1. Connect to `DT_Tech`, install/trust only the public `ca.crt`, and open the
   printed HTTPS URL without a certificate warning.
2. Verify an incorrect password is rejected, then log in with the supplied login.
3. Check API requests use the same HTTPS origin. Test a lesson, streamed updates,
   approved test-file upload/download, and microphone/camera permissions.
4. Verify service worker registration and confirm `/admin`, `/api/admin/jobs`,
   `/docs`, `/openapi.json` and internal service ports remain inaccessible.

Normal lessons, uploads and edits can write application data; use approved test
content for that end-to-end test. Our checks did not write existing records.

The macOS application firewall was disabled; no global firewall setting changed.
Packet-filter status could not be read because `/dev/pf` access was denied.
Office Wi-Fi client isolation, VLAN routing, endpoint security or router rules
remain unverified until the second-device check. macOS did not report the SSID
through `networksetup`; confirm `DT_Tech` in Wi-Fi settings. No router forwarding
or public exposure should be enabled.

## Files changed

- `brain/lan.py`: HTTPS forwarding, local password enforcement and LAN restrictions.
- `brain/lan_auth.py`: private credential files, salted hashes and password checks.
- `brain/lan_setup.py`: local CA/server certificate and generated password setup.
- `run-lan.sh`, `run-ipad.sh`: gateway launch/setup/check/password commands.
- `lan.env.example`, `.env.lan`: supported settings and the pinned office subnet.
- `.gitignore`: keep local credentials, certificates, keys and settings out of Git.
- `tests/test_lan.py`, `tests/test_lan_setup.py`, `tests/test_lan_transport.py`:
  password/policy, setup preservation/reset, and real TLS transport checks.
- `README.md`, `ipad/README.md`, `LAN.md`: simple startup and device instructions.
