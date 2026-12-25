"""Independently inspect the three recorded web payments through Testnet Horizon.
Read-only. No signing, setup or submission. Testnet history can expire.
"""
from decimal import Decimal
from stellar_sdk import Network, TransactionEnvelope
from stellar_sdk.operation import ClaimClaimableBalance, Payment, PathPaymentStrictReceive
import requests

ENDPOINT = "https://horizon-testnet.stellar.org/transactions/"
HASHES = [
    "50d1b8e5c8072e660cbe3c9df7d2a66a4fc9774863e1969ab3b485cad3577798",
    "438529acffc96e9e503efc016f23cd87c2e746d273138ed6e115110914b66cdc",
    "d744af7cf63a114efe789d337123e32001f6f025ae7f53ae766eaed5628f36e3"
]


def inspect(txid, ledger, expected, invoice, cap):
    response = requests.get(ENDPOINT + txid, timeout=20)
    if response.status_code == 404:
        raise SystemExit("This transaction is no longer indexed. Run a new Testnet checkout.")
    response.raise_for_status()
    row = response.json()
    env = TransactionEnvelope.from_xdr(row["envelope_xdr"], Network.TESTNET_NETWORK_PASSPHRASE)
    if (env.hash_hex(), row["hash"], row["ledger"], row["successful"]) != (txid, txid, ledger, expected):
        raise ValueError("Unexpected network record")
    ops = env.transaction.operations
    claim, = [op for op in ops if isinstance(op, ClaimClaimableBalance)]
    pay, = [op for op in ops if isinstance(op, Payment)]
    swaps = [op for op in ops if isinstance(op, PathPaymentStrictReceive)]
    if pay.asset.code != "DEMO" or Decimal(pay.amount) != Decimal(invoice) or pay.source != claim.source:
        raise ValueError("Unexpected invoice or source")
    if len(ops) != (7 if cap else 3) or len(swaps) != (1 if cap else 0):
        raise ValueError("Wrong transaction shape")
    if cap and (Decimal(swaps[0].send_max) != Decimal(cap) or Decimal(swaps[0].dest_amount) != Decimal("0.6")):
        raise ValueError("Unexpected conversion parameters")
    print(ledger, "applied" if expected else "rolled back", invoice, "DEMO invoice", len(ops), "operations")
    return claim.balance_id, claim.source.account_id, pay.destination.account_id, pay.asset.issuer


if __name__ == "__main__":
    blocked = inspect(HASHES[0], 6426930, False, "35", "0.10")
    applied = inspect(HASHES[1], 6426936, True, "35", "0.15")
    funded = inspect(HASHES[2], 6426951, True, "12.75", None)
    if blocked != applied or funded[0] == applied[0]:
        raise ValueError("Check the claim identities.")
    print("Verified the original claim ID, buyer, shop and issuer across failure and retry.")
    print("Verified the separate funded checkout without a conversion.")
