"""Constrained, disposable Testnet accounts and independently checkable order receipts."""

from decimal import Decimal as D
from hashlib import sha256
import re
import threading
import time

import requests
from stellar_sdk import (
    Account, Asset, Claimant, DecoratedSignature, Keypair, Network,
    TransactionBuilder, TransactionEnvelope, xdr,
)
from stellar_sdk.exceptions import BadSignatureError
from claims import validate_claim
from reserves import ceiling, snapshot, target

HORIZON = "https://horizon-testnet.stellar.org"
FAUCET = "https://friendbot.stellar.org/"
NETWORK = Network.TESTNET_NETWORK_PASSPHRASE
XLM = Asset.native()
MAX_AGE = 300
BASE_FEE = 1000
CLAIM_ID = re.compile(r"00000000[a-f0-9]{64}")


class Pending(Exception):
    """Do not submit again. Look up the original transaction hash."""


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _hex(value, digits):
    _require(isinstance(value, str) and re.fullmatch(f"[0-9a-fA-F]{{{digits}}}", value),
             "Invalid hexadecimal key or signature.")
    return bytes.fromhex(value)


def amount(value):
    _require(isinstance(value, str) and re.fullmatch(r"(?:0|[1-9][0-9]?)\.[0-9]{2}", value)
             and D("0.01") <= D(value) <= 50, "Use 0.01 to 50.00 DEMO with two decimal places.")
    return D(value)


def order_digest(order):
    """The merchant link and both SDKs commit to the exact same order terms."""
    amount(order["amount"])
    _require(isinstance(order["id"], str) and re.fullmatch("[0-9a-f]{32}", order["id"])
             and type(order["expires"]) is int, "Invalid order reference or expiry.")
    terms = "|".join(["firstspend:v2", "stellar:testnet", order["id"], order["shop"],
                      "DEMO", order["issuer"], order["amount"], str(order["expires"])])
    return sha256(terms.encode("utf-8")).digest()


def _validate(order, p, cap):
    order_digest(order)
    _require(order["shop"] == p["shop"] and order["issuer"] == p["issuer"]
             and p["network"] == "stellar:testnet" and type(p["funded"]) is bool,
             "This order does not match the checkout environment.")
    _require(isinstance(p.get("claim"), str) and CLAIM_ID.fullmatch(p["claim"]), "Attach a payout first.")
    remaining = amount(p["total"]) - amount(order["amount"])
    _require(remaining >= 0, "This payout does not cover the bill.")
    if p["funded"] or remaining == 0:
        _require(cap is None, "This payment needs no conversion.")
    else:
        _require(cap == ceiling(remaining) or (cap == "0.10" and remaining > D("0.15")),
                 "The conversion limit must fit the change on this invoice.")
    _require(not p.get("hasLine") or (p.get("existing") and p["funded"]),
             "Invalid existing trustline.")


class Horizon:
    """The only endpoints used for payments are on the public Stellar Testnet."""

    def __init__(self):
        self.http = requests.Session()
        self.http.headers.update({"User-Agent": "FirstSpend-Testnet/2.0"})

    def get(self, path, optional=False, **params):
        response = self.http.get(HORIZON + path, params=params, timeout=(6, 15))
        if optional and response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    def fund(self, address):
        if not self.get("/accounts/" + address, optional=True):
            response = self.http.get(FAUCET, params={"addr": address}, timeout=(6, 45))
            response.raise_for_status()
        for _ in range(10):
            account = self.get("/accounts/" + address, optional=True)
            if account:
                return account
            time.sleep(1)
        raise ValueError("The Testnet faucet funding is not visible yet. Try again later.")

    def post(self, tx):
        """Known pre-inclusion errors alone invalidate the draft. Never resubmit on timeout."""
        try:
            response = self.http.post(HORIZON + "/transactions", data={"tx": tx.to_xdr()},
                                      timeout=(6, 35), allow_redirects=False)
            if response.status_code == 400:
                codes = response.json().get("extras", {}).get("result_codes", {})
                if codes.get("transaction") == "tx_failed":
                    return next((c for c in codes.get("operations", []) if c != "op_success"), "tx_failed")
                if codes.get("transaction") in {"tx_too_late", "tx_bad_seq", "tx_insufficient_fee",
                                               "tx_bad_auth", "tx_insufficient_balance"}:
                    raise ValueError("Stellar declined the transaction before inclusion. Refresh the quote.")
        except (requests.RequestException, TypeError, AttributeError):
            pass
        return None

    def lookup(self, txid):
        _hex(txid, 64)
        for attempt in range(8):
            if attempt:
                time.sleep(1)
            record = self.get("/transactions/" + txid, optional=True)
            if record and record.get("hash") == txid:
                return record
        raise Pending("Waiting for Stellar to confirm this transaction.")


def _builder(public, sequence, expires):
    return TransactionBuilder(Account(public, int(sequence)), NETWORK, BASE_FEE).add_time_bounds(0, expires)


def send_setup(net, builder, *keys):
    """Bootstrap and external payout transactions use disposable accounts only."""
    tx = builder.build()
    for key in keys:
        tx.sign(key)
    net.post(tx)
    row = net.lookup(tx.hash_hex())
    _require(row["successful"] and row["hash"] == tx.hash_hex(), "Stellar declined the Testnet setup.")
    return row


def creation_id(row):
    # The last operation in an internal or companion CLI payout creates the balance.
    result = xdr.TransactionResult.from_xdr(row["result_xdr"]).result.results[-1].tr
    return result.create_claimable_balance_result.balance_id.to_xdr_bytes().hex()


class Market:
    """One issuer, market maker and merchant per server run. No secret persists to disk."""

    def __init__(self):
        self.lock = threading.Lock()
        self.source = Keypair.random()
        self.issuer = Keypair.random()
        self._shop, self._maker = Keypair.random(), Keypair.random()
        self.public = dict(issuer=self.issuer.public_key, shop=self._shop.public_key, maker=self._maker.public_key)
        self.asset = Asset("DEMO", self.issuer.public_key)
        self.ready = False
        self.sponsors = {}

    def sponsor_for(self, buyer):
        # A returning Testnet buyer can reuse its fee account within this server run.
        with self.lock:
            if buyer not in self.sponsors:
                self.sponsors[buyer] = Keypair.random()
            return self.sponsors[buyer]

    def ensure(self, net):
        # Called only while the issuer lock is held. One account funds all buyer setups.
        if self.ready:
            return
        _require(net.get("/")["network_passphrase"] == NETWORK, "Expected Stellar Testnet.")
        p = self.public
        owner = self.source.public_key
        try:
            account = net.fund(owner)
        except requests.RequestException as error:
            raise ValueError("The Stellar Testnet faucet is unavailable. Please try again later.") from error
        b = _builder(owner, account["sequence"], int(time.time()) + MAX_AGE)
        for role, balance in (("shop", "4"), ("issuer", "500"), ("maker", "505")):
            b.append_create_account_op(p[role], balance)
        for role in ("shop", "maker"):
            b.append_change_trust_op(self.asset, source=p[role])
        # Controlled prices, real orders. A separate payer can buy DEMO for its own claims.
        b.append_payment_op(p["maker"], self.asset, "500", source=p["issuer"])
        b.append_manage_sell_offer_op(XLM, self.asset, "500", "0.2", source=p["maker"])
        b.append_manage_sell_offer_op(self.asset, XLM, "500", "6", source=p["maker"])
        send_setup(net, b, self.source, self.issuer, self._shop, self._maker)
        self._shop = self._maker = None
        self.ready = True

    def open(self, net, p):
        with self.lock:
            self.ensure(net)
            owner = self.source.public_key
            account = net.get("/accounts/" + owner)
            b = _builder(owner, account["sequence"], int(time.time()) + MAX_AGE)
            if not p.get("existing"):
                b.append_create_account_op(p["buyer"], "1.6" if p["funded"] else "1")
            previous = p.get("existing") and net.get("/accounts/" + p["sponsor"], optional=True)
            if not previous:
                b.append_create_account_op(p["sponsor"], "5")
            elif p["external"]:
                # No account setup or new claim required. This session has no setup hash.
                return {"hash": None}
            keys = [self.source]
            if not p["external"]:
                b.append_create_claimable_balance_op(self.asset, p["total"], [Claimant(p["buyer"])],
                                                     source=p["issuer"])
                keys.append(self.issuer)
            return send_setup(net, b, *keys)


_MARKET = Market()


def environment():
    """Allocate public identities immediately. No network writes until the first buyer opts in."""
    return dict(_MARKET.public)


def _payment(order, p, cap, sequence, expires):
    """Build the unsigned transaction from the immutable order, buyer facts and chosen cap."""
    _validate(order, p, cap)
    _require(type(expires) is int and 0 < expires <= order["expires"], "Invalid transaction expiry.")
    if "reclaimAt" in p:
        _require(expires < p["reclaimAt"], "The sender's recovery window overlaps the quote.")
    user = p["buyer"]
    asset = Asset("DEMO", p["issuer"])
    b = _builder(p["sponsor"], sequence, expires).add_hash_memo(order_digest(order))
    if not p["funded"]:
        b.append_begin_sponsoring_future_reserves_op(user)
    if not p.get("hasLine"):
        b.append_change_trust_op(asset, source=user)
    if not p["funded"]:
        b.append_end_sponsoring_future_reserves_op(source=user)
    b.append_claim_claimable_balance_op(p["claim"], source=user)
    b.append_payment_op(p["shop"], asset, order["amount"], source=user)
    if order["amount"] == p["total"] and not p.get("hasLine"):
        b.append_change_trust_op(asset, limit="0", source=user)
    elif cap is not None:
        b.append_path_payment_strict_receive_op(user, asset, cap, XLM, f"{target(p, order):.7f}", [], source=user)
        b.append_revoke_trustline_sponsorship_op(user, asset)
    return b.build()


def _conversion(path, p, quantity):
    """Sum the actual DEMO taken by direct-path offers, never the estimate or cap."""
    last = path["last"]
    expected = int(quantity * 10_000_000)
    _require(last["destination"] == p["buyer"] and last["asset"] == "native"
             and int(last["amount"]) == expected, "Incorrect XLM credit.")
    spent = received = 0
    demo = {"credit_alphanum4": {"asset_code": "DEMO", "issuer": p["issuer"]}}
    for offer in path["offers"]:
        fill, = offer.values()
        _require(fill["asset_bought"] == demo and fill["asset_sold"] == "native",
                 "Wrong asset in direct conversion.")
        spent += int(fill["amount_bought"])
        received += int(fill["amount_sold"])
    _require(received == expected and spent > 0, "Incomplete conversion.")
    return D(spent) / 10_000_000


def _outcome(row, p, order, cap, count):
    """Return the historical result of this transaction alone, immune to later shop deposits."""
    result = xdr.TransactionResult.from_xdr(row["result_xdr"]).to_json_dict()
    success = row["successful"]
    _require(type(success) is bool and str(row["fee_charged"]) == result["fee_charged"],
             "Unexpected ledger metadata.")
    raw = result["result"]["txsuccess" if success else "txfailed"]
    _require(len(raw) == count, "Unexpected operation result count.")
    ops = [op.get("opinner", {}) for op in raw]
    claimed = any(op.get("claim_claimable_balance") == "success" for op in ops)
    paid = any(op.get("payment") == "success" for op in ops)
    cost = D(0)
    if success:
        _require(claimed and paid, "Missing payment or claim result.")
        code = "tx_success"
        if cap is not None:
            cost = _conversion(ops[5]["path_payment_strict_receive"]["success"], p, target(p, order))
            _require(cost <= D(cap), "Conversion exceeded the signed limit.")
    elif claimed and paid and any(op.get("path_payment_strict_receive") == "over_sendmax" for op in ops):
        code = "op_over_source_max"
    elif any(isinstance(op.get("payment"), str) and op["payment"] in
             ("no_trust", "not_authorized", "line_full", "no_destination") for op in ops):
        code = "op_no_trust"
    elif any(op.get("path_payment_strict_receive") == "too_few_offers" for op in ops):
        code = "op_too_few_offers"
    else:
        code = "tx_failed"
    # Only a claim which actually succeeded inside a rolled-back attempt is known to survive.
    invoice = D(order["amount"]) if success else D(0)
    change = D(p["total"]) - invoice - cost if success else D(0)
    # Projected from the preflight snapshot, never a live wallet balance.
    xlm = D(p.get("openingXlm", "1.6" if p["funded"] else "1")) + (target(p, order) if cost else 0)
    return dict(hash=row["hash"], ledger=int(row["ledger"]), success=success,
                claimAvailable=claimed and not success, buyerTokens=f"{change:.7f}",
                buyerXlm=f"{xlm:.7f}", shopTokens=f"{invoice:.7f}", sponsoring=0,
                fee=str(row["fee_charged"]), code=code, cost=f"{cost:.7f}")


def inspect_payment(order, info, prepared, cap, *, net=None):
    """Merchant/restart verification from public data, without a live signing session."""
    try:
        net = net or Horizon()
        row = net.lookup(prepared["hash"])
        tx = TransactionEnvelope.from_xdr(row["envelope_xdr"], NETWORK)
        expected = _payment(order, info, cap, tx.transaction.sequence - 1, prepared["expires"])
        _require(expected.to_xdr() == prepared["xdr"] and
                 expected.hash_hex() == tx.hash_hex() == prepared["hash"] == row["hash"],
                 "Transaction does not match the signed order.")
        return _outcome(row, info, order, cap, len(expected.transaction.operations))
    except Pending:
        raise
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, IndexError,
            ArithmeticError) as error:
        raise Pending("The original transaction has not yet been verified.") from error


class Engine:
    def __init__(self, buyer_hex: str, funded=False, total="50.00", external=False, existing=False):
        _require(type(funded) is bool and type(external) is bool, "Invalid wallet options.")
        amount(total)
        self._buyer = Keypair.from_raw_ed25519_public_key(_hex(buyer_hex, 64))
        _require(type(existing) is bool and not (existing and funded), "Use automatic reserve detection.")
        self._sponsor = _MARKET.sponsor_for(self._buyer.public_key) if existing else Keypair.random()
        self._pub = dict(environment(), buyer=self._buyer.public_key, sponsor=self._sponsor.public_key,
                         funded=funded, external=external, existing=existing, total=total,
                         claim=None, network="stellar:testnet")
        self._net = Horizon()
        self._draft = self._sent = self._result = None
        self._started = False

    def _check_claim(self, row, claim):
        details = validate_claim(row, self._pub, claim)
        if self._pub.get("claim"):
            _require(all(details.get(k) == self._pub.get(k) for k in ("reclaimer", "reclaimAt")),
                     "Payout conditions changed. Check the claim again.")
        return details

    def _profile(self, account):
        p = self._pub
        _require(account and account["account_id"] == p["buyer"] and
                 p["buyer"] not in (p["shop"], p["issuer"], p["sponsor"], p["maker"]),
                 "Select a funded Stellar Testnet account distinct from the demo accounts.")
        weights = {s["key"]: s["weight"] for s in account["signers"]}
        _require(weights.get(p["buyer"], 0) >= max(1, account["thresholds"]["med_threshold"]),
                 "Use an account whose main key can approve a payment on its own.")
        ledger = self._net.get("/ledgers", order="desc", limit=1)["_embedded"]["records"][0]
        return snapshot(account, p["issuer"], ledger["base_reserve_in_stroops"])

    def setup(self):
        p = self._pub
        if "origin" in p:
            return dict(p)
        _require(not self._started, "Start a fresh checkout to create a new wallet.")
        self._started = True
        try:
            account = self._net.get("/accounts/" + p["buyer"], optional=True)
            if p["existing"]:
                p.update(self._profile(account))
            else:
                _require(account is None, "Use a fresh disposable buyer key.")
            row = _MARKET.open(self._net, p)
            if not p["external"]:
                claim = creation_id(row)
                self._check_claim(self._net.get("/claimable_balances/" + claim), claim)
                p["claim"] = claim
            p["origin"] = row["hash"]
            return dict(p)
        except (requests.RequestException, KeyError, Pending) as error:
            raise ValueError("Could not confirm setup on Stellar Testnet. Try a fresh wallet.") from error

    def attach(self, claim):
        p = self._pub
        _require(p["external"] and "origin" in p and (not p["claim"] or p["claim"] == claim),
                 "Use a fresh external payout session.")
        _require(isinstance(claim, str) and CLAIM_ID.fullmatch(claim), "Invalid claim ID.")
        p.update(self._check_claim(self._net.get("/claimable_balances/" + claim, optional=True), claim))
        p["claim"] = claim
        return dict(p)

    def _accounts(self):
        return [self._net.get("/accounts/" + self._pub[role]) for role in ("buyer", "shop", "sponsor")]

    def _line(self, account):
        return next((line for line in account["balances"] if line.get("asset_code") == "DEMO"
                     and line.get("asset_issuer") == self._pub["issuer"]), None)

    def _claim(self):
        return self._net.get("/claimable_balances/" + self._pub["claim"], optional=True)

    def _route(self, quantity):
        issuer = self._pub["issuer"]
        paths = self._net.get("/paths/strict-receive", source_assets=f"DEMO:{issuer}",
                              destination_asset_type="native", destination_amount=f"{quantity:.7f}")
        prices = [D(r["source_amount"]) for r in paths["_embedded"]["records"]
                  if r.get("path") == [] and r.get("source_asset_code") == "DEMO"
                  and r.get("source_asset_issuer") == issuer and r.get("destination_asset_type") == "native"
                  and D(r["destination_amount"]) == quantity and D(r["source_amount"]) > 0]
        _require(prices, "No direct route for the required XLM. No payment was submitted. Try again later.")
        return f"{min(prices):.7f}"

    def prepare(self, order, cap=None):
        if self._sent:
            self.reconcile()
        _require(not self._result or not self._result["success"], "This claim has already been spent.")
        p = self._pub
        _validate(order, p, cap)
        self._draft = None
        try:
            self._check_claim(self._claim(), p["claim"])
            buyer, shop, sponsor = self._accounts()
            line = self._line(shop)
            _require(line and line["is_authorized"] and D(line["limit"]) - D(line["balance"])
                     - D(line["buying_liabilities"]) >= D(order["amount"]), "The shop cannot receive this invoice.")
            if p.get("existing"):
                _require(all(p[k] == v for k, v in self._profile(buyer).items()),
                         "Wallet balances changed. Reconnect the wallet for a fresh reserve check.")
            held = self._line(buyer)
            if p.get("hasLine"):
                _require(held and held["is_authorized"] and D(held["limit"]) - D(held["balance"])
                         - D(held["buying_liabilities"]) >= D(p["total"]),
                         "Your existing trustline cannot receive the full payout.")
            else:
                _require(held is None, "The buyer already has a trustline. Use a new session.")
            quantity = target(p, order)
            cost = self._route(quantity) if cap is not None else "0.00"
            remaining = D(p["total"]) - D(order["amount"])
            _require(D(cost) <= D(ceiling(remaining)),
                     f"The reserve costs {D(cost):f} DEMO, above the {ceiling(remaining)} available limit. "
                     "No payment was submitted. Use an exact payout or fund the wallet first.")
            if cap == "0.10" and remaining > D("0.15"):
                _require(D(cost) > D("0.10"), "At this price the rejection test would pay the bill.")
        except (requests.RequestException, KeyError) as error:
            raise ValueError("Could not verify Testnet balances or price. Request a new quote.") from error
        now = int(time.time())
        expires = min(now + MAX_AGE, order["expires"], p.get("reclaimAt", order["expires"]+1)-1)
        _require(expires > now, "The invoice or payout window has closed.")
        tx = _payment(order, p, cap, sponsor["sequence"], expires)
        q = dict(hash=tx.hash_hex(), xdr=tx.to_xdr(), expires=expires, cost=cost, xlm=f"{quantity:.7f}",
                 operations=[type(op).__name__ for op in tx.transaction.operations])
        self._draft = dict(order), q.copy(), cap
        return q

    def clear_unapplied(self, hashes):
        """The order journal has proved these transactions cannot settle."""
        if self._sent and self._sent[1]["hash"] in hashes:
            self._sent = None

    def submit(self, signature_hex: str, *, before_broadcast=None):
        if self._sent:
            raise Pending("The payment was sent. Check its status by hash.")
        _require(self._draft is not None, "Request a new quote before signing.")
        _, q, _ = self._draft
        _require(time.time() < q["expires"], "Quote expired. Request a fresh one.")
        tx = TransactionEnvelope.from_xdr(q["xdr"], NETWORK)
        _require(tx.hash_hex() == q["hash"], "The stored transaction changed.")
        signature = _hex(signature_hex, 128)
        try:
            self._buyer.verify(tx.hash(), signature)
        except BadSignatureError as error:
            raise ValueError("Buyer signature does not match this quote.") from error
        tx.signatures.append(DecoratedSignature(self._buyer.signature_hint(), signature))
        tx.sign(self._sponsor)
        if before_broadcast:
            before_broadcast()
        self._sent, self._draft, self._result = self._draft, None, None
        try:
            self._net.post(tx)
        except ValueError:
            self._sent = None  # Horizon positively rejected the transaction before inclusion.
            raise
        except requests.RequestException:
            pass
        return self.reconcile()

    def reconcile(self):
        if self._sent is None:
            _require(self._result is not None, "No payment to reconcile.")
            return dict(self._result)
        order, prepared, cap = self._sent
        self._result = inspect_payment(order, self._pub, prepared, cap, net=self._net)
        self._sent = None
        return dict(self._result)
