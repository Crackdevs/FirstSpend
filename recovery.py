"""Read-only non-inclusion proof for expired, uncertain Testnet submissions."""
from datetime import datetime

import requests
from stellar_sdk import TransactionEnvelope

from engine import HORIZON, NETWORK, _payment


def unapplied_ledger(order, context):
    """Return a ledger number only if inclusion is impossible, otherwise None.

    The source sponsor's sequence must still be exactly one below the signed
    transaction's sequence at a ledger whose close time is beyond maxTime.
    Horizon's Latest-Ledger header pins the account snapshot to that ledger.
    A changed sequence, stale response, bad envelope or missing data fails closed.
    """
    try:
        info, draft = context["info"], context["prepared"]
        tx = TransactionEnvelope.from_xdr(draft["xdr"], NETWORK)
        seq = tx.transaction.sequence - 1
        sponsor, expiry = info["sponsor"], draft["expires"]
        expected = _payment(order, info, context["cap"], seq, expiry)
        if (expected.to_xdr() != draft["xdr"] or tx.hash_hex() != draft["hash"]
                or tx.transaction.source.account_id != sponsor
                or tx.transaction.preconditions.time_bounds.max_time != expiry):
            return None
        with requests.Session() as http:
            response = http.get(f"{HORIZON}/accounts/{sponsor}", timeout=(6, 15), allow_redirects=False)
            if response.status_code != 200:
                return None
            account = response.json()
            ledger = int(response.headers["Latest-Ledger"])
            if (ledger <= 0 or account["account_id"] != sponsor or account["sequence"] != str(seq)
                    or int(account["last_modified_ledger"]) > ledger):
                return None
            response = http.get(f"{HORIZON}/ledgers/{ledger}", timeout=(6, 15), allow_redirects=False)
            if response.status_code != 200:
                return None
            closed = response.json()
            stamp = datetime.fromisoformat(closed["closed_at"])
            if closed["sequence"] == ledger and stamp.tzinfo and stamp.timestamp() > expiry:
                return ledger
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError,
            ArithmeticError, OSError, IndexError, EOFError):
        return None
    return None
