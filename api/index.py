"""Vercel HTTP entry point. Refuse unsafe or unconfigured persistent storage."""
import contextlib
import os
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit


class Unavailable(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b'{"error":{"code":"PREVIEW_NOT_CONFIGURED","message":"Preview configuration is incomplete."}}'
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_GET
    do_POST = do_GET
    do_PUT = do_GET
    do_PATCH = do_GET
    do_DELETE = do_GET
    do_OPTIONS = do_GET


handler = Unavailable
# Provider variables must be entered directly in the project dashboard. Never
# load local credential files or fall back to an ephemeral demonstration DB.
required = ("DATABASE_URL", "RE_ADMIN_DATABASE_URL", "RE_MASTER_KEY", "RE_REDIS_URL")
try:
    shared_mode = (os.environ.get("RE_SHARED_STATE", "") or "").strip().lower()
    shared_url_scheme = urlsplit(os.environ.get("RE_REDIS_URL", "")).scheme.lower()
    secure_shared_state = shared_mode in ("", "redis") and shared_url_scheme == "rediss"
except Exception:
    secure_shared_state = False
ready = (
    all(bool(os.environ.get(key)) for key in required)
    and os.environ.get("RE_ENV") == "production"
    and os.environ.get("RE_DB") == "postgres"
    and os.environ.get("RE_DB_STRICT") == "1"
    and os.environ.get("RE_SKIP_BOOT_MIGRATE") == "1"
    and secure_shared_state
)
if ready:
    # Vercel workers are independent and their filesystem is ephemeral. A secure
    # shared Redis backend is mandatory for rate limits, epochs, revocations and
    # one-time security claims; never start with per-instance memory/file state.
    os.environ["RE_SHARED_STATE"] = "redis"
    os.environ.setdefault("RE_DATA_DIR", "/tmp/realtor-runtime")
    os.environ["RE_AUTOMATION_TICK"] = "0"
    # A Preview must not seed a database whose tenant snapshot is unavailable.
    os.environ["RE_REQUIRE_EXISTING_DATA"] = "1"
    # Serverless instances must not answer from a boot-time copy: read tenant
    # records and sessions from the database on each request.
    os.environ["RE_STATELESS_READS"] = "1"
    os.environ["RE_FRESH_SESSIONS"] = "1"
    # Initialization failures must not leak provider diagnostics to build logs.
    with open(os.devnull, "w") as sink:
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            try:
                from app.server import Handler
                from app.store import STORE
                if STORE.backend is not None:
                    handler = Handler
            except Exception:
                handler = Unavailable


_RuntimeHandler = handler


class handler(_RuntimeHandler):
    """Explicit entry-point class for Vercel function detection."""
    pass
