"""Small, durable invoice and attempt journal for the local Testnet checkout.

No private keys, raw session tokens, signed envelopes or buyer signatures are
persisted. A pending reservation commits *before* co-signing. Its public
context is sufficient to verify the hash after a process or browser restart.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import threading
import time

DEFAULT_DB = Path(__file__).resolve().with_name(".firstspend.sqlite3")


def fingerprint(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class ClientError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def check(condition, message, status=400):
    if not condition:
        raise ClientError(message, status)


class Orders:
    """Keep the SQLite lock short. Network calls run outside this class."""

    def __init__(self, path=DEFAULT_DB):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS invoices (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, amount TEXT NOT NULL,
                shop TEXT NOT NULL, issuer TEXT NOT NULL,
                created INTEGER NOT NULL, expires INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS by_owner ON invoices(owner);
            CREATE TABLE IF NOT EXISTS attempts (
                hash TEXT PRIMARY KEY, invoice TEXT NOT NULL REFERENCES invoices(id),
                session TEXT NOT NULL, context TEXT NOT NULL,
                state TEXT CHECK(state IN ('pending','paid','failed')) NOT NULL,
                receipt TEXT
            );
            CREATE INDEX IF NOT EXISTS by_invoice ON attempts(invoice);
            CREATE UNIQUE INDEX IF NOT EXISTS one_settlement ON attempts(invoice)
                WHERE state IN ('pending','paid');
            -- NULL means staged, zero means interrupted before broadcast,
            -- positive identifies an expiry proof from that closed ledger.
            CREATE TABLE IF NOT EXISTS unsent (
                hash TEXT PRIMARY KEY, invoice TEXT NOT NULL REFERENCES invoices(id),
                session TEXT NOT NULL, proof_ledger INTEGER
            );
            CREATE INDEX IF NOT EXISTS unsent_by_invoice ON unsent(invoice);
        """)
        # An outstanding marker proves the sender has not yet been authorized
        # to broadcast. Cancel it atomically, even if an old worker is alive.
        # Old databases never had markers. Their pending rows remain locked.
        with self.db:
            self.db.execute("""
                DELETE FROM attempts WHERE state='pending' AND hash IN (
                    SELECT hash FROM unsent WHERE proof_ledger IS NULL
                )
            """)
            self.db.execute("UPDATE unsent SET proof_ledger=0 WHERE proof_ledger IS NULL")

    def close(self):
        with self.lock:
            self.db.close()

    def issue(self, merchant, amount, env):
        uid = secrets.token_hex(16)
        created = int(time.time())
        with self.lock, self.db:
            self.db.execute("""
                INSERT INTO invoices(id, owner, amount, shop, issuer, created, expires)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (uid, fingerprint(merchant), amount, env["shop"], env["issuer"],
                  created, created + 3600))
        return self.get(uid, env)

    def _public(self, row, env):
        order = {key: row[key] for key in ("id", "amount", "shop", "issuer", "created", "expires")}
        stale = any(order[k] != env[k] for k in ("shop", "issuer"))
        expired = stale or order["expires"] <= time.time()
        order.update(stale=stale, status="expired" if expired else "open",
                     pendingHash=None, attempts=[])
        order["notSubmitted"] = [r["hash"] for r in self.db.execute("""
            SELECT hash FROM unsent WHERE invoice=? AND proof_ledger IS NOT NULL ORDER BY rowid
        """, (order["id"],))]
        for item in self.db.execute("""
            SELECT hash, state, receipt FROM attempts WHERE invoice=? ORDER BY rowid
        """, (order["id"],)):
            if item["state"] == "pending":
                order.update(status="pending", pendingHash=item["hash"])
            else:
                order["attempts"].append(json.loads(item["receipt"]))
                if item["state"] == "paid":
                    order["status"] = "paid"
        return order

    def get(self, uid, env):
        with self.lock:
            row = self.db.execute("SELECT * FROM invoices WHERE id=?", (uid,)).fetchone()
            check(row, "Invoice not found on this server.", 404)
            return self._public(row, env)

    def listing(self, merchant, env):
        with self.lock:
            rows = self.db.execute("SELECT * FROM invoices WHERE owner=? ORDER BY rowid DESC",
                                   (fingerprint(merchant),))
            return [self._public(row, env) for row in rows]

    def attempt(self, uid, digest, session=None):
        with self.lock:
            row = self.db.execute("""
                SELECT session, context, receipt, NULL AS proof_ledger,
                       EXISTS (SELECT 1 FROM unsent WHERE hash=attempts.hash) AS staging
                  FROM attempts WHERE invoice=? AND hash=?
                UNION ALL
                SELECT session, NULL, NULL, proof_ledger, 0
                  FROM unsent WHERE invoice=? AND hash=? AND proof_ledger IS NOT NULL
            """, (uid, digest, uid, digest)).fetchone()
            if not row:
                return None
            if session is not None:
                check(row["session"] == fingerprint(session), "Wrong checkout session.", 409)
            if row["staging"]:
                return None, dict(pending=True, orderId=uid, hash=digest)
            if row["proof_ledger"] is not None:
                return None, dict(notSubmitted=True, orderId=uid, hash=digest,
                                  proofLedger=row["proof_ledger"] or None)
            return json.loads(row["context"]), json.loads(row["receipt"]) if row["receipt"] else None

    def reserve(self, order, key, context, *, staged=False):
        """The unique partial index arbitrates two buyers approving at once."""
        draft = context["prepared"]
        with self.lock, self.db:
            check(time.time() < min(order["expires"], draft["expires"]),
                  "The quote or invoice expired. Review the current invoice.", 409)
            try:
                self.db.execute("""
                    INSERT INTO attempts(hash, invoice, session, context, state)
                    VALUES (?, ?, ?, ?, 'pending')
                """, (draft["hash"], order["id"], fingerprint(key),
                      json.dumps(context, allow_nan=False)))
                if staged:
                    self.db.execute("INSERT INTO unsent(hash, invoice, session) VALUES (?, ?, ?)",
                                    (draft["hash"], order["id"], fingerprint(key)))
            except sqlite3.IntegrityError as exc:
                raise ClientError("A payment is already pending or confirmed. Check the invoice.", 409) from exc

    def authorize_broadcast(self, digest):
        """Commit the uncertainty boundary immediately before the network write."""
        with self.lock, self.db:
            authorized = self.db.execute("""
                DELETE FROM unsent WHERE hash=? AND proof_ledger IS NULL AND EXISTS (
                    SELECT 1 FROM attempts WHERE hash=? AND state='pending'
                )
            """, (digest, digest))
            check(authorized.rowcount == 1, "Payment interrupted. Check the invoice.", 409)

    def expire_unapplied(self, uid, digest, ledger):
        """Only after a ledger beyond maxTime proves the source sequence unused."""
        check(type(ledger) is int and ledger > 0, "Missing expiry evidence.", 409)
        with self.lock, self.db:
            inserted = self.db.execute("""
                INSERT OR IGNORE INTO unsent(hash, invoice, session, proof_ledger)
                    SELECT hash, invoice, session, ? FROM attempts
                    WHERE hash=? AND invoice=? AND state='pending'
            """, (ledger, digest, uid))
            if inserted.rowcount:
                self.db.execute("DELETE FROM attempts WHERE hash=? AND state='pending'", (digest,))

    def release(self, digest):
        """Only called on definite rejection before ledger inclusion."""
        with self.lock, self.db:
            self.db.execute("DELETE FROM unsent WHERE hash=? AND proof_ledger IS NULL", (digest,))
            self.db.execute("DELETE FROM attempts WHERE hash=? AND state='pending'", (digest,))

    def finalize(self, result):
        """Multiple readers can reconcile the same hash. The first receipt is permanent."""
        with self.lock, self.db:
            self.db.execute("""
                UPDATE attempts SET state=?, receipt=? WHERE hash=? AND state='pending'
            """, ("paid" if result["success"] else "failed",
                  json.dumps(result, allow_nan=False), result["hash"]))
            row = self.db.execute("SELECT receipt FROM attempts WHERE hash=?",
                                  (result["hash"],)).fetchone()
            check(row and row["receipt"], "No matching submission.", 409)
            return json.loads(row["receipt"])
