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
| Existing DEMO trustline | Either | Claim and pay. Leave the existing line open. |

Only Stellar classic operations are needed. No Soroban contract is deployed. The sponsor pays network fees, including failures. The original disposable wallet route buys 0.60 XLM through a direct [strict-receive path](https://developers.stellar.org/docs/data/apis/horizon/api-reference/list-strict-receive-payment-paths). For change of 0.15 DEMO or less the disposable wallet skips its 0.10 XLM buffer and buys 0.50 XLM. The maximum conversion is the lesser of the change and 0.15 DEMO. A deliberate 0.10 failure test is available only with more than 0.15 change and a quote above 0.10. An improved price before inclusion could make that test succeed. The signed maximum is authoritative.

Existing accounts use the latest Testnet base reserve. [reserves.py](../reserves.py) subtracts the reserve for two base units plus subentries and sponsoring units less sponsored units, and also subtracts selling liabilities. [Stellar’s reserve description](https://developers.stellar.org/docs/learn/fundamentals/lumens) explains these terms. The account buys only the shortfall. Stale balances, unaffordable quotes, unsupported account states and conflicting return predicates stop preparation. An existing authorized trustline needs capacity for the entire claim. The account's main key must cover the medium threshold. The in-memory fee account is reused for a returning buyer in the current server run. Concurrent quotes for that buyer may compete for a sequence number and require a fresh review.

For [timed payouts](../claims.py), the buyer must be unconditional. A second claimant must match the balance sponsor and use a negated absolute-before condition. The quote ends at least one second before the recovery time, which is also checked by JavaScript. This policy avoids a race even when Stellar would still let the buyer claim. A sponsor address alone does not establish sender identity. [claim_evidence.py](../claim_evidence.py) additionally checks the actual source of the exercise payments and the sender recovery transaction.

The optional [Varial adapter](../web/connected.js) checks the Testnet network, signer, reviewed transaction and returned signature. The packaged public replay and study omit both wallet SDKs. The public replay's user-initiated check compares transaction IDs, ledgers and outcomes against Horizon. For full transaction reconstruction use the two read-only commands in the README. Testnet resets and pruning can make records unavailable.

The original sponsor requirement ends via trustline closure or revocation. The buyer keeps the XLM when converted, with 0.50 reserved for the trustline and 0.10 free in this setup. The shop sees the value of the payment operation in the identified transaction. Conversion consumption comes from the actual path fills in result XDR. Change and the illustrated XLM totals are calculated from that outcome and the controlled opening state. The receipt describes one transaction. Later unrelated deposits or withdrawals do not change it.

## Recovery and boundaries

[orders.py](../orders.py) reserves each invoice in SQLite. A unique partial index permits only one pending or successful payment per invoice. Ledger failures stay in the payment history. Checking the original hash never resubmits a payment.

* **Before broadcast.** The reservation and a marker commit together. After signature checks and co-signing, the worker must remove that marker in a committed transaction immediately before sending. A restart cancels outstanding markers atomically. A delayed worker can no longer send a cancelled payment. The journal keeps the cancelled hash separate from ledger receipts.
* **After the marker is removed.** Treat the payment as potentially sent, even if the worker died before reaching Horizon. Check the original hash. After the quote expires, [recovery.py](../recovery.py) can also prove that an unconfirmed payment cannot settle. It rebuilds the exact transaction and checks that the sponsor's source sequence is still one below the transaction's sequence at a ledger closed strictly after the signed expiry. The [Latest-Ledger header](https://developers.stellar.org/docs/data/apis/horizon/api-reference/structure/consistency) ties the account snapshot to that ledger. See Stellar's [sequence and time-bound rules](https://developers.stellar.org/docs/learn/fundamentals/transactions/operations-and-transactions).
* **When evidence is incomplete.** A missing transaction, a local timeout, a changed sequence or an unavailable ledger leaves the invoice locked for further investigation. Legacy pending reservations have no marker and follow the same conservative checks. A confirmed non-inclusion permits a new review only while the invoice and its issuing environment remain valid. A restart rotates the demo environment and requires a new invoice for unpaid orders.

[Service tests](../tests/test_service.py) exercise interruption, restart, a delayed worker, duplicate requests and the old journal format. [Expiry tests](../tests/test_recovery.py) use offline Horizon responses, including stale timestamps, consumed sequences and mismatched ledgers.

The local database lives in `.firstspend.sqlite3` and stores public payment context and hashed session identifiers. It is excluded from Git and from the release archive. Keep the server process running. After a restart, the shop environment rotates, old open links expire and confirmed orders remain inspectable. An active buyer session expires after an hour of inactivity. The browser saves a non-exportable key in IndexedDB where supported, with a 24-hour lifetime and cleanup on use. The wallet reference is tab-scoped. An unsupported storage mode relies on memory only. The buyer can remove the wallet from **Invoice details**. Invoices expire in one hour. Payment links expose the corresponding public receipt to anyone who has the link.

The server binds only to 127.0.0.1. To test a QR code across devices, use a trusted private TLS reverse proxy with access controls and a preserved Host header. Set `FIRSTSPEND_ORIGIN` to the exact HTTPS origin with no trailing slash, then start the server. Only that host and origin are accepted in this mode. A localhost QR link cannot direct a phone to your laptop. The app is designed for supervised use, with a process limit of 60 disposable wallets. Do not expose this development server directly to the public.

A production integration would require merchant authentication, independent wallet testing, broader issuer and claim policies, operational sponsor controls and sustainable market liquidity. This demo has one test issuer, one test merchant, a direct order-book route and no fiat redemption. There is no partner integration or user study result.

## Run the browser journeys

Start with `python run.py --test`. Install Node 22+ for the cross-SDK and simulated wallet checks. After the launcher installs dependencies, invoke the following using that Python environment. On Windows use `.venv\Scripts\python.exe` if necessary, or `.venv/bin/python` on Unix.

```sh
python tests/journeys.py --port 18486 --once
```

Open [the test harness](http://127.0.0.1:18486/journeys.html) within three minutes. It uses the checkout and buyer signing code with a simulated ledger, extension and isolated in-memory order book. The server exits after the browser reports its result. It does not contact Stellar. The ten journeys test rejection and retry, equal invoices, fixed terms after reload, lost responses, merchant verification, receipt history, exact payment, a tight conversion ceiling, a returnable payment via the simulated extension and an unaffordable conversion.

## Capture another run

Use a new working copy to preserve the included proof. With the live server running, follow the two-invoice walkthrough and leave the second invoice open. To include a small external payment, perform the 1.04 → 0.80 example in the same environment with a disposable buyer. For this v2 capture, remove `--return-after 86400` from the suggested sender command. The v2 verifier expects a single unconditional claimant. Use the sender's creation transaction hash for `--small-origin`. For timed payouts and a returning buyer, use [exercise.py](../exercise.py) instead.

```sh
python evidence.py --capture --small-origin SENDER_TRANSACTION_HASH
python evidence.py
python export.py
```

Omit `--small-origin` and its value if there was no external payment. The capture explicitly rewrites the sample evidence. The exporter refreshes `web/demo.js` and `FirstSpend.html`. Review the data before sharing. The verifier checks recorded transactions against Testnet while they remain indexed. A reset can make historical verification unavailable.
