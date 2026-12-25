"""Create an independent DEMO claim for a disposable FirstSpend Testnet buyer.

Example: python external_payout.py --buyer G... --issuer G... --amount 1.04

This standalone payer never contacts the application server, reads its session
or accesses the shop's keys. It uses Friendbot and the public Testnet order book.
"""

import argparse
import json
import time

import requests
from stellar_sdk import Account, Asset, Claimant, Keypair, TransactionBuilder

from engine import BASE_FEE, MAX_AGE, NETWORK, XLM, Horizon, Pending, amount, creation_id


def create_payout(buyer, issuer, total, net=None):
    for value in (buyer, issuer):
        Keypair.from_public_key(value)
    if buyer == issuer:
        raise ValueError("Use distinct Testnet accounts.")
    limit = amount(total) * 6  # Controlled Testnet ask. Never send more than 6 XLM per DEMO.
    asset = Asset("DEMO", issuer)
    net = net or Horizon()
    if net.get("/")["network_passphrase"] != NETWORK:
        raise ValueError("Expected Stellar Testnet.")
    for address in (buyer, issuer):
        if not net.get("/accounts/" + address, optional=True):
            raise ValueError("Create the external payout wallet before running this command.")
    payer = Keypair.random()
    account = net.fund(payer.public_key)
    b = TransactionBuilder(Account(payer.public_key, int(account["sequence"])), NETWORK, BASE_FEE)
    b.add_time_bounds(0, int(time.time()) + MAX_AGE)
    b.append_change_trust_op(asset)
    b.append_path_payment_strict_receive_op(payer.public_key, XLM, str(limit), asset, total, [])
    b.append_create_claimable_balance_op(asset, total, [Claimant(buyer)])
    tx = b.build()
    tx.sign(payer)
    try:
        net.post(tx)
        row = net.lookup(tx.hash_hex())
    except (Pending, requests.RequestException) as error:
        raise ValueError("Unknown result. Check this Testnet hash before trying again: " + tx.hash_hex()) from error
    if not row["successful"] or row["hash"] != tx.hash_hex():
        raise ValueError("Testnet payout failed. Check the order book and transaction " + tx.hash_hex())
    return dict(network="stellar:testnet", buyer=buyer, issuer=issuer, payer=payer.public_key,
                total=total, claim=creation_id(row), hash=tx.hash_hex())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--buyer", required=True)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--amount", required=True, help="DEMO amount with exactly two places, e.g. 1.04")
    args = parser.parse_args()
    try:
        print(json.dumps(create_payout(args.buyer, args.issuer, args.amount), indent=2))
    except (ValueError, requests.RequestException) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
