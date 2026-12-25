# Testing the checkout

## Three ways to inspect a payment

- **Recorded** — [proof-v2.json](proof-v2.json) contains public invoice terms, the unsigned transaction templates, account IDs and ledger references from the browser run. The merchant tab in the standalone replay reports both equal-priced orders at capture. The untouched order has no ledger transaction.
- **Live** — one browser issues a payment link. A separate tab opens it, generates a disposable non-exportable buyer key and checks the invoice before signing. Select **Verify on Stellar** on the merchant side to re-fetch that payment, including a historical failure after a retry. Each tab has its own merchant session. Use different browser profiles to simulate strangers.
- **Independent readback** — `python run.py --check-ledger` needs no running app, browser, database, private key or account setup. It verifies the included public evidence against Stellar. Compare the linked Horizon data directly or use a separate Testnet client. The app also retains a [historical experiment](verified.json) and [earlier browser checks](../verify_run.py) from before signed invoice references.

## What gets signed

The server chooses a random 128-bit invoice ID, displayed with an eight-character prefix. The full ID is in the payment link, the receipt and the signed commitment. A user may change the size of a disposable payout before creating it. No buyer endpoint accepts a change to the bill. Invoice terms are fixed in SQLite.

[Python](../engine.py) and [JavaScript](../web/verify.js) independently build the same unsigned envelope. The memo is the SHA-256 digest of this UTF-8 string, with no trailing newline and no spaces.

```text
firstspend:v2|stellar:testnet|{full lowercase invoice ID}|{shop address}|DEMO|{issuer address}|{two-place amount}|{expiry in Unix seconds}
```

The browser also checks all operations, sources, invoice parties, asset, claim, network, maximum conversion, fee, expiry, unsigned XDR and hash. The buyer authorizes the Testnet transaction hash through WebCrypto. The server verifies the detached signature and co-signs its own constrained template. Each quote expires within five minutes and no later than the invoice. Trust in the app's delivery and original merchant identity remains a prerequisite.

| Buyer at setup | Purchase | Operations |
|---|---|---|
| 1 XLM | Partial | Begin sponsorship, open trustline, end sponsorship setup, claim, pay, strict-receive conversion, revoke sponsorship |
| 1 XLM | Exact | Begin sponsorship, open trustline, end sponsorship setup, claim, pay, close new trustline |
| 1.60 XLM | Partial | Open trustline, claim, pay |
| 1.60 XLM | Exact | Open trustline, claim, pay, close new trustline |

Only Stellar classic operations are needed. No Soroban contract is deployed. The sponsor pays network fees, including failed transactions. In the first route, a direct [strict-receive path](https://developers.stellar.org/docs/data/apis/horizon/api-reference/list-strict-receive-payment-paths) buys 0.60 XLM. The seeded price is 0.12 DEMO. The normal maximum is 0.15, while a deliberate test uses 0.10 only when the quote exceeds it. The checkout declines missing or unaffordable routes. An improved price before inclusion could make the deliberate test succeed. The signed maximum is authoritative.

The original sponsor requirement ends via trustline closure or revocation. The buyer keeps the XLM when converted, with 0.50 reserved for the trustline and 0.10 free in this setup. The shop sees the value of the payment operation in the identified transaction. Conversion consumption comes from the actual path fills in result XDR. Change and the illustrated XLM totals are calculated from that outcome and the controlled opening state. The receipt describes one transaction. Later unrelated deposits or withdrawals do not change it.

## Recovery and boundaries

[orders.py](../orders.py) reserves the order in a SQLite transaction before a network write. A unique partial index permits only one pending or successful payment per invoice. Failures remain in history. Repeated submissions of the same authorized hash return the known result or reconcile it. An ambiguous response keeps the lock. Look up the original hash and avoid signing again. A server crash between reserving the order and submitting to Horizon can leave an order locked pending manual investigation. There is no automatic unlock based only on a missing hash.

The local database lives in `.firstspend.sqlite3` and stores public payment context and hashed session identifiers. It is excluded from Git and from the release archive. Keep the server process running. After a restart, the shop environment rotates, old open links expire and confirmed orders remain inspectable. An active buyer session expires after an hour of inactivity. The browser saves a non-exportable key in IndexedDB where supported, with a 24-hour lifetime and cleanup on use. The wallet reference is tab-scoped. An unsupported storage mode relies on memory only. The buyer can remove the wallet from **Invoice details**. Invoices expire in one hour. Payment links expose the corresponding public receipt to anyone who has the link.

The server binds only to 127.0.0.1. To test a QR code across devices, use a trusted private TLS reverse proxy with access controls and a preserved Host header. Set `FIRSTSPEND_ORIGIN` to the exact HTTPS origin with no trailing slash, then start the server. Only that host and origin are accepted in this mode. A localhost QR link cannot direct a phone to your laptop. The app is designed for supervised use, with a process limit of 60 disposable wallets. Do not expose this development server directly to the public.

A production integration would require merchant authentication, existing wallet support, issuer and claim policy, operational sponsor controls, robust reconciliation and sustainable market liquidity. This demo has one test issuer, one test merchant, a direct order-book route, one unconditional claim per wallet and no fiat redemption. There is no partner integration or user study result.

## Run the browser journeys

Start with `python run.py --test`. It runs 40 offline checks with Node 22+ available, including SDK interoperability and altered envelopes. Three test groups are skipped without Node. After the launcher installs dependencies, invoke the following using that Python environment. On Windows use `.venv\Scripts\python.exe` if necessary, or `.venv/bin/python` on Unix.

```sh
python tests/journeys.py --port 18486 --once
```

Open [the test harness](http://127.0.0.1:18486/journeys.html) within three minutes. It uses the real checkout and buyer signing code, with a simulated ledger and an isolated in-memory order book. The server exits after the browser reports its result. It does not contact Stellar. The seven journeys test recorded failure and retry, identical invoices and QR links, fixed terms across reload, a lost response, merchant verification, receipt history and exact payment on a small payout.

## Capture another run

Use a new working copy if you want to preserve the included proof unchanged. With the live server running, follow the two-invoice walkthrough and leave the second invoice open. To include a small external payment, perform the 1.04 → 0.80 example in the same environment. Pass the sender transaction hash from the separate payout command, not the checkout hash.

```sh
python evidence.py --capture --small-origin SENDER_TRANSACTION_HASH
python evidence.py
python export.py
```

Omit `--small-origin` and its value if there was no external payment. The capture explicitly rewrites the sample evidence. The exporter refreshes `web/demo.js` and `FirstSpend.html`. Review the data before sharing. The verifier checks recorded transactions against Testnet while they remain indexed. A reset can make historical verification unavailable.
