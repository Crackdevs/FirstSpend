"""FirstSpend Testnet checkout. Loopback only, with optional trusted HTTPS reverse proxy."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import threading
import time

import qrcode
from qrcode.image.svg import SvgPathFillImage

from engine import Engine, Pending, environment, inspect_payment
from reserves import ceiling, target
from orders import ClientError, DEFAULT_DB, Orders, check

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {
    "index.html": "text/html; charset=utf-8", "style.css": "text/css", "mark.svg": "image/svg+xml",
    "vendor/HankenGrotesk.woff2": "font/woff2", "vendor/GeistMono.woff2": "font/woff2",
    "cedar.svg": "image/svg+xml", "vendor/Inter.woff2": "font/woff2",
    **{name: "text/javascript" for name in (
        "app.js", "record.js", "verify.js", "demo.js", "wallet.js",
        "vendor/stellar-sdk.min.js", "vendor/varial-sdk.min.js", "connected.js",
    )},
}
TOKEN = re.compile(r"[0-9a-f]{64}")
ORDER_ID = re.compile(r"[0-9a-f]{32}")
AMOUNT = re.compile(r"(?:0|[1-9][0-9]?)(?:\.[0-9]{1,2})?")
CLAIM = re.compile(r"00000000[0-9a-f]{64}")
SIGNATURE = re.compile(r"[0-9a-f]{128}")
MAX_SESSIONS = 60


def matches(regex, value):
    return isinstance(value, str) and regex.fullmatch(value) is not None


def amount(value):
    check(matches(AMOUNT, value) and 0 < Decimal(value) <= 50,
          "Use 0.01 to 50.00 DEMO with at most two decimal places.")
    return f"{Decimal(value):.2f}"


def public_origin(raw):
    """No wildcards, forwarded headers, userinfo, path, query or fragment."""
    if raw is None:
        return None
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    pattern = rf"https://((?:{label}\.)+[a-z]{{2,63}})(?::([1-9][0-9]{{0,4}}))?"
    m = re.fullmatch(pattern, raw)
    if not m or len(m[1]) > 253 or (m[2] and (int(m[2]) > 65535 or int(m[2]) == 443)):
        raise ValueError("Set FIRSTSPEND_ORIGIN to an exact HTTPS origin like https://demo.example")
    return raw


def require_open(order):
    check(order["status"] != "expired", "This invoice expired. Ask the merchant for a fresh link.", 410)
    check(order["status"] == "open", "This invoice has a pending or confirmed payment.", 409)
    check(len(order["attempts"]) < 12, "Attempt limit reached. Ask for a fresh invoice.", 409)


def decorate(order, context, receipt):
    if receipt.get("hash") != context["prepared"]["hash"]:
        raise Pending("Waiting for the original transaction.")
    info = context["info"]
    extras = ({"xlm": f"{target(info, order):.7f}"} if "xlm" in context["prepared"] else {})
    return {**receipt, **extras, "invoice": order["amount"], "orderId": order["id"], "cap": context["cap"],
            "funded": info["funded"], "total": info["total"], "claim": info["claim"],
            "buyer": info["buyer"], "quotedCost": context["prepared"]["cost"]}


@dataclass
class Checkout:
    order_id: str
    identity: tuple
    engine: object
    touched: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)
    info: dict | None = None
    draft: dict | None = None
    cap: str | None = None

    def prepare(self, order, cap):
        if order.get("notSubmitted"):
            self.engine.clear_unapplied(order["notSubmitted"])
        check(self.info.get("claim"), "Attach your Testnet payout before review.", 409)
        remaining = Decimal(self.info["total"]) - Decimal(order["amount"])
        if self.info["funded"] or remaining == 0:
            check(cap is None, "This payment needs no conversion.")
        else:
            check(cap == ceiling(remaining) or (cap == "0.10" and remaining > Decimal("0.15")),
                  "Choose a limit that fits the change on this invoice.")
        if self.draft and self.cap == cap and self.draft["expires"] > time.time() + 15:
            return self.draft
        self.draft = None
        self.cap = cap
        self.draft = self.engine.prepare(order, cap)
        return self.draft

    def submit(self, book, order, data):
        check(self.draft and self.draft["hash"] == data["hash"], "Review the current quote.", 409)
        signature = data.get("signature")
        check(matches(SIGNATURE, signature), "Invalid signature format.")
        context = {"info": self.info, "prepared": self.draft, "cap": self.cap}
        book.reserve(order, data["key"], context, staged=True)
        self.draft = None
        try:
            result = self.engine.submit(signature, before_broadcast=lambda: book.authorize_broadcast(data["hash"]))
        except ValueError:
            # Engine's ValueError contract means definitely not submitted.
            # A timeout or other unknown result must retain the reservation.
            book.release(data["hash"])
            raise
        return book.finalize(decorate(order, context, result))


class Service:
    """Session keys stay in memory. SQLite arbitrates competing buyers by invoice."""

    def __init__(self, factory=Engine, db_path=DEFAULT_DB, env=environment, inspect=inspect_payment):
        self.factory, self.env, self.inspect = factory, env, inspect
        self.sessions = {}
        self.lock = threading.Lock()
        self.book = Orders(db_path)
        self.wallets_created = 0

    def _session(self, key, order, identity):
        with self.lock:
            now = time.monotonic()
            for token, item in list(self.sessions.items()):
                if now - item.touched > 3600 and not item.lock.locked():
                    del self.sessions[token]
            if key not in self.sessions:
                check(identity, "Wallet session expired. Inspect any signed hash before starting again.", 410)
                check(self.wallets_created < MAX_SESSIONS, "Demo wallet limit reached. Restart the server.", 429)
                public, funded, total, external, existing = identity
                engine = self.factory(public, funded=funded, total=total, external=external,
                                      **({"existing": True} if existing else {}))
                self.sessions[key] = Checkout(order["id"], identity, engine)
                self.wallets_created += 1
            session = self.sessions[key]
            check(session.order_id == order["id"], "This wallet belongs to another invoice.", 409)
            check(identity is None or identity == session.identity,
                  "A different wallet is already using this session.", 409)
            session.touched = now
            return session

    def _lookup(self, order, digest, action, key=None):
        attempt = self.book.attempt(order["id"], digest, key)
        if attempt is None:
            check(action == "submit",
                  "No submission recorded for this invoice and hash. Check Stellar before retrying.", 409)
            return None
        context, known = attempt
        if context is None or (known and action != "verify"):
            return known
        # A merchant verification always fetches the actual ledger transaction.
        # Reconciliation after restart uses the same path without signing keys.
        try:
            result = self.inspect(order, context["info"], context["prepared"], context["cap"])
        except Pending:
            if known or context["prepared"]["expires"] >= time.time():
                raise
            # A timeout, a missing hash or a wall-clock deadline is never enough.
            from recovery import unapplied_ledger
            ledger = unapplied_ledger(order, context)
            if ledger:
                self.book.expire_unapplied(order["id"], digest, ledger)
                current = self.book.attempt(order["id"], digest, key)
                if current and current[1]:
                    return current[1]
            raise
        result = decorate(order, context, result)
        if known:
            check(known == result, "The stored receipt differs from the ledger.", 409)
            return result
        return self.book.finalize(result)

    def dispatch(self, action, data):
        check(action in ("issue", "orders", "order", "verify", "reconcile", "start",
                         "attach", "prepare", "submit"), "Unknown endpoint.", 404)
        if action in ("issue", "orders"):
            merchant = data.get("merchant")
            check(matches(TOKEN, merchant), "Missing merchant credentials.")
            if action == "issue":
                return self.book.issue(merchant, amount(data.get("amount")), self.env())
            return {"orders": self.book.listing(merchant, self.env())}

        uid = data.get("id")
        check(matches(ORDER_ID, uid), "Invalid invoice reference.")
        order = self.book.get(uid, self.env())
        if action == "order":
            return order
        if action in ("reconcile", "verify", "submit"):
            check(matches(TOKEN, data.get("hash")), "Invalid transaction hash.")
            if action != "submit":
                return self._lookup(order, data["hash"], action)

        key = data.get("key")
        check(matches(TOKEN, key), "Invalid checkout session.")
        check(not (data.keys() & {"invoice", "amount", "issuer", "shop", "expires", "xdr"}),
              "Only the merchant can set invoice terms.")
        identity = None
        if action == "start":
            require_open(order)
            public, funded, external = data.get("publicKey"), data.get("funded"), data.get("external", False)
            check(matches(TOKEN, public) and type(funded) is bool and type(external) is bool,
                  "Invalid wallet options.")
            total = amount(data.get("total"))
            change = Decimal(total) - Decimal(order["amount"])
            check(change >= 0, "This payout does not cover the invoice.")
            existing = data.get("existing", False)
            check(type(existing) is bool and not (existing and funded), "Invalid account mode.")
            identity = (public, funded, total, external, existing)
        if action == "submit":
            # The caller may have missed the response and the process may have restarted.
            # Let concurrent requests in a live session queue behind the original submit.
            with self.lock:
                active = key in self.sessions
            if not active:
                known = self._lookup(order, data["hash"], action, key)
                if known:
                    return known

        session = self._session(key, order, identity)
        with session.lock:
            order = self.book.get(uid, self.env())
            if action == "submit":
                known = self._lookup(order, data["hash"], action, key)
                if known:
                    return known
            require_open(order)
            if action == "start":
                if session.info is None:
                    info = session.engine.setup()
                    check(all(info[k] == order[k] for k in ("issuer", "shop")),
                          "Testnet environment changed. Ask for a new invoice.", 409)
                    session.info = info
                return session.info
            check(session.info is not None, "Finish opening your wallet first.", 409)
            if action == "attach":
                claim = data.get("claim")
                check(session.identity[3] and matches(CLAIM, claim), "Invalid external claim.")
                check(session.info.get("claim") in (None, claim), "A different claim is already attached.", 409)
                if not session.info.get("claim"):
                    session.info = session.engine.attach(claim)
                return session.info
            if action == "prepare":
                return session.prepare(order, data.get("cap"))
            return session.submit(self.book, order, data)


class Handler(BaseHTTPRequestHandler):
    server_version = "FirstSpend"
    def log_message(self, *args):
        pass  # No request bodies, session tokens or signing material in server logs.

    def send_bytes(self, status, mime, body):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; "
                         "style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def respond(self, status, obj):
        self.send_bytes(status, "application/json", json.dumps(obj, allow_nan=False).encode())

    def origin(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1:
            return None
        host = hosts[0]
        if self.server.origin:
            return self.server.origin if self.server.origin == "https://" + host else None
        if host in {f"{h}:{self.server.server_port}" for h in ("localhost", "127.0.0.1")}:
            return "http://" + host
        return None

    def do_GET(self):
        origin = self.origin()
        if not origin:
            return self.respond(403, {"error": "Use the configured checkout origin."})
        if not self.path.startswith("/"):
            return self.respond(400, {"error": "Bad path."})
        name = self.path.split("?", 1)[0][1:] or "index.html"
        if name == "api/health":
            return self.respond(200, {"network": "stellar:testnet", "status": "ready", "version": 2})
        if name.startswith("api/qr/") and matches(ORDER_ID, name[7:]):
            try:
                self.server.service.dispatch("order", {"id": name[7:]})
            except ClientError as exc:
                return self.respond(exc.status, {"error": str(exc)})
            code = qrcode.make(f"{origin}/#pay/{name[7:]}", image_factory=SvgPathFillImage)
            return self.send_bytes(200, "image/svg+xml", code.to_string())
        if name not in ASSETS or not (WEB / name).is_file():
            return self.respond(404, {"error": "Unknown file."})
        self.send_bytes(200, ASSETS[name], (WEB / name).read_bytes())

    def do_POST(self):
        try:
            origin = self.origin()
            check(origin and self.headers.get_all("Origin") == [origin]
                  and self.headers.get("X-FirstSpend") == "demo", "Use the same checkout origin.", 403)
            check("Transfer-Encoding" not in self.headers and
                  len(self.headers.get_all("Content-Length", [])) == 1, "Unexpected request framing.")
            check(self.headers.get_content_type() == "application/json", "JSON required.", 415)
            length = self.headers.get("Content-Length", "")
            check(length.isdigit() and 0 < int(length) <= 4096, "Invalid request size.", 413)
            check(self.path.startswith("/api/"), "Unknown endpoint.", 404)
            body = json.loads(self.rfile.read(int(length)))
            check(isinstance(body, dict), "Expected an object.")
            self.respond(200, self.server.service.dispatch(self.path[5:], body))
        except ClientError as exc:
            self.respond(exc.status, {"error": str(exc)})
        except Pending:
            self.respond(202, {"pending": True})
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.respond(400, {"error": "Malformed JSON."})
        except ValueError as exc:
            self.respond(422, {"error": str(exc)[:240]})
        except (ConnectionError, BrokenPipeError):
            pass
        except Exception:
            self.respond(503, {"error": "Testnet is unavailable. If you signed, check the original hash in Receipts."})


def create_server(port=18479, service=None):
    origin = public_origin(os.environ.get("FIRSTSPEND_ORIGIN"))
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.origin = origin
    httpd.service = service or Service()
    return httpd


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18479)
    args = parser.parse_args()
    with create_server(args.port) as server:
        url = server.origin or f"http://127.0.0.1:{server.server_port}"
        print(f"FirstSpend | {url} | Testnet only", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
