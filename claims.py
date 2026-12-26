"""FirstSpend's intentionally narrow Stellar Testnet payout policy."""

from datetime import datetime, timezone
from decimal import Decimal
import re
import time

from stellar_sdk import StrKey


def _deadline(predicate):
    """Accept only Horizon NOT(BEFORE_ABSOLUTE_TIME), checking both encodings."""
    error = "Sender recovery needs a single absolute time in UTC."
    if not isinstance(predicate, dict) or set(predicate) != {"not"}:
        raise ValueError(error)
    before = predicate["not"]
    # Current Testnet Horizon emits snake_case, older clients expose camelCase.
    if isinstance(before, dict) and set(before) <= {"abs_before", "abs_before_epoch"}:
        names = {"abs_before": "absBefore", "abs_before_epoch": "absBeforeEpoch"}
        before = {names[key]: value for key, value in before.items()}
    if not isinstance(before, dict) or not before or set(before) - {"absBefore", "absBeforeEpoch"}:
        raise ValueError(error)
    times = set()
    if "absBeforeEpoch" in before:
        epoch = before["absBeforeEpoch"]
        if not isinstance(epoch, str) or not re.fullmatch(r"[0-9]{1,12}", epoch):
            raise ValueError(error)
        times.add(int(epoch))
    if "absBefore" in before:
        stamp = before["absBefore"]
        if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp):
            raise ValueError(error)
        try:
            when = datetime.fromisoformat(stamp)
        except ValueError as exc:
            raise ValueError(error) from exc
        times.add(int((when - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds()))
    if len(times) != 1 or not 0 < min(times) <= 253402300799:  # Through UTC year 9999.
        raise ValueError(error)
    return times.pop()


def validate_claim(row, p, claim, now=None):
    """Validate the exact asset and buyer. Return any sender recovery terms.

    The buyer remains unconditional on Stellar. FirstSpend stops *earlier* than
    the sender's first eligible ledger to prevent a race for the same payout.
    Sponsored third-party recovery and arbitrary predicate trees are excluded.
    """
    if row is None:
        raise ValueError("Payout no longer available. It may have been claimed or taken back by the sender.")
    if (not isinstance(row, dict) or not isinstance(claim, str)
            or not re.fullmatch(r"00000000[a-f0-9]{64}", claim) or row.get("id") != claim
            or row.get("asset") != f"DEMO:{p['issuer']}" or not isinstance(row.get("amount"), str)
            or not re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,7})?", row["amount"])
            or Decimal(row["amount"]) != Decimal(p["total"])):
        raise ValueError("The payout must match this claim ID, amount and DEMO issuer.")
    entries = row.get("claimants")
    if (not isinstance(entries, list) or len(entries) not in (1, 2)
            or any(not isinstance(e, dict) or set(e) != {"destination", "predicate"} for e in entries)):
        raise ValueError("Expected a buyer and at most one sender with a recovery time.")
    buyers = [entry for entry in entries if entry["destination"] == p["buyer"]]
    if (len(buyers) != 1 or buyers[0]["predicate"] != {"unconditional": True}
            or buyers[0]["predicate"]["unconditional"] is not True):
        raise ValueError("Only payouts immediately available to this buyer are supported.")
    terms = {}
    if len(entries) == 2:
        other = next(e for e in entries if e["destination"] != p["buyer"])
        sender = other["destination"]
        if (not isinstance(sender, str) or not StrKey.is_valid_ed25519_public_key(sender)
                or sender != row.get("sponsor")):
            raise ValueError("The recovery account must sponsor this payout.")
        cutoff = _deadline(other["predicate"])
        if cutoff <= (time.time() if now is None else now):
            raise ValueError("The sender can take this payout back now. Checkout has stopped.")
        terms = {"reclaimAt": cutoff, "reclaimer": sender}
    if any(key in p and p[key] != terms.get(key) for key in ("reclaimAt", "reclaimer")):
        raise ValueError("The payout recovery terms changed. Check the original claim.")
    return terms
