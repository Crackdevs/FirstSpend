"""Offline browser journeys for FirstSpend. Serve this test harness on its own loopback port.

From the project root, with the project dependencies installed:
    python tests/journeys.py --port 18486
    Visit http://127.0.0.1:18486/journeys.html in a modern browser.

For CI, add --once and navigate a browser to the same URL. The process exits 0 only
after a passing report. The HTML root also exposes data-result="passed" or "failed".
Orders use in-memory SQLite. An offline fixture replaces Testnet. The browser still
constructs a non-exportable key, rebuilds the XDR and signs the actual draft hash.
"""
import argparse
from decimal import Decimal
from http.server import ThreadingHTTPServer
from pathlib import Path
import secrets
import sys
import threading
import time
from unittest.mock import patch

from stellar_sdk import Keypair

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent))

import engine
from server import Handler, Service


def address():
    return Keypair.random().public_key


class OfflineBuyer:
    """Public templates and local signature checks, no Testnet connections or co-signing."""

    def __init__(self, sandbox, public, *, funded, total, external, existing=False):
        self.sandbox = sandbox
        self.buyer = Keypair.from_raw_ed25519_public_key(bytes.fromhex(public))
        self.info = dict(sandbox.ids, network="stellar:testnet", buyer=self.buyer.public_key,
                         funded=funded, total=total, sponsor=address(), external=external,
                         origin=secrets.token_hex(32),
                         claim=None if external else "00000000" + secrets.token_hex(32))
        self.sequence = 100
        if existing:
            self.info.update(existing=True, funded=False, openingXlm="1.1500000",
                             minimumXlm="1.0000000", sellingXlm="0.0000000",
                             availableXlm="0.1500000", baseXlm="0.5000000", hasLine=False)

    def setup(self):
        return dict(self.info)

    def attach(self, claim):
        self.info.update(claim=claim, reclaimer=address(), reclaimAt=int(time.time())+160)
        return dict(self.info)

    def prepare(self, order, cap):
        limit = min(int(time.time()) + 250, order["expires"], self.info.get("reclaimAt", order["expires"])-1)
        self.sequence += 1
        tx = engine._payment(order, self.info, cap, self.sequence, limit)
        self.hash = tx.hash_hex()
        self.cap = cap
        self.order = order
        self.xlm = engine.target(self.info, order)
        self.cost = self.xlm * Decimal("0.20")
        if self.cost > Decimal(self.info["total"]) - Decimal(order["amount"]):
            raise ValueError("No payment was submitted. Use an exact payout or fund the wallet first.")
        return dict(hash=self.hash, xdr=tx.to_xdr(), expires=limit, cost=f"{self.cost:.7f}", xlm=f"{self.xlm:.7f}",
                    operations=[type(op).__name__ for op in tx.transaction.operations])

    def submit(self, signature, *, before_broadcast=None):
        self.buyer.verify(bytes.fromhex(self.hash), bytes.fromhex(signature))
        if before_broadcast:
            before_broadcast()
        paid = self.cap is None or self.cost <= Decimal(self.cap)
        converted = paid and self.cap is not None
        price = self.cost if converted else Decimal(0)
        shop = Decimal(self.order["amount"]) if paid else Decimal(0)
        change = Decimal(self.info["total"]) - shop - price if paid else Decimal(0)
        result = dict(hash=self.hash, ledger=self.sequence, success=paid, claimAvailable=not paid,
                      buyerTokens=f"{change:.7f}", shopTokens=f"{shop:.7f}", sponsoring=0, fee="700",
                      buyerXlm=str(Decimal(self.info.get("openingXlm", "1.6" if self.info["funded"] else "1")) +
                                   (self.xlm if converted else 0)),
                      cost=f"{price:.7f}", code="tx_success" if paid else "op_over_source_max")
        self.sandbox.results[self.hash] = (self.order["id"], self.info, self.cap, result)
        if not paid:
            # Simulate a lost response. The browser must recover by original hash.
            raise engine.Pending()
        return result


class OfflineService(Service):
    def __init__(self):
        self.results = {}
        self.ids = dict(issuer=address(), shop=address(), maker=address())
        super().__init__(lambda *a, **kw: OfflineBuyer(self, *a, **kw), ":memory:",
                         lambda: self.ids, self.lookup)

    def lookup(self, order, info, prepared, cap):
        uid, original, limit, result = self.results[prepared["hash"]]
        if (uid, original, limit) != (order["id"], info, cap):
            raise ValueError("Wrong fixture reference")
        return dict(result)


class TestHandler(Handler):
    def send_header(self, keyword, value):
        # The shipping app disallows framing. Relax this only inside this test process.
        if keyword.lower() == "content-security-policy":
            value = value.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        super().send_header(keyword, value)

    def do_GET(self):
        # The mock extension runs only in the isolated offline browser test server.
        if self.path == "/vendor/varial-sdk.min.js" and self.origin():
            return self.send_bytes(200, "text/javascript", (TESTS / "wallet_fixture.js").read_bytes())
        files = {"/journeys.html": "text/html; charset=utf-8", "/journeys.js": "text/javascript"}
        if self.path in files and self.origin():
            return self.send_bytes(200, files[self.path], (TESTS / self.path[1:]).read_bytes())
        return super().do_GET()

    def do_POST(self):
        if self.path in ("/journeys/passed", "/journeys/failed"):
            if not self.origin() or self.headers.get("Origin") != self.origin():
                return self.respond(403, {"error": "Invalid test origin"})
            self.server.passed = self.path == "/journeys/passed"
            self.respond(200, {"ok": True})
            print("Browser journeys", "passed" if self.server.passed else "failed", flush=True)
            self.server.reported.set()
            return
        return super().do_POST()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=18486, type=int)
    parser.add_argument("--once", action="store_true", help="Exit on the first result or after 180 seconds.")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535 or args.port == 18479:
        parser.error("Choose a dedicated test port between 1024 and 65535, distinct from the real checkout.")
    with (ThreadingHTTPServer(("127.0.0.1", args.port), TestHandler) as server,
          patch.object(engine, "Horizon", side_effect=AssertionError("Network access disabled for journeys"))):
        server.origin = None
        server.service = OfflineService()
        server.reported = threading.Event()
        print(f"Offline only | http://127.0.0.1:{args.port}/journeys.html", flush=True)
        try:
            if args.once:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    if not server.reported.wait(timeout=180):
                        sys.exit("No browser reported a result within 180 seconds.")
                    return 0 if server.passed else 1
                finally:
                    server.shutdown()
            else:
                server.serve_forever()
        except KeyboardInterrupt:
            return 1
        finally:
            server.service.book.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
