# FirstSpend

**Spend it while it’s pending.** Two bills cost 35 DEMO each. You have 50 waiting to be claimed and zero available to spend. FirstSpend pays the selected bill from that payout in one Stellar transaction. If the reserve conversion exceeds your limit, the shop gets zero and the claim rolls back.

[![FirstSpend illustrated Testnet walkthrough](docs/cover.png)](docs/FirstSpend.mp4)

[Try the interactive replay](https://crackdevs.github.io/FirstSpend/) · [Watch the 58-second walkthrough](https://crackdevs.github.io/FirstSpend/FirstSpend.mp4) · [Open the evidence](docs/proof-v2.json) · [Get the single-file replay](https://github.com/Crackdevs/FirstSpend/raw/refs/heads/main/FirstSpend.html)

Built for **Stellar Hacks Full Orbit**. The merchant is fictional. All transactions in this demo use disposable Stellar Testnet accounts and a valueless asset called DEMO. The silent video illustrates a verified run.

**Try it in a minute.** [Replay the failed attempt](https://crackdevs.github.io/FirstSpend/), review the new limit and pay. Look at the two merchant invoices. Then choose **See Testnet proof → Check against Stellar**. On the [Receipts page](https://crackdevs.github.io/FirstSpend/#receipts), open **Inspect the three outcomes** to follow a returning wallet through a small purchase, a second purchase and a sender recovery. These are team tests.

[Try the two-minute checkout study](https://crackdevs.github.io/FirstSpend/test/) · [Study method and privacy](docs/study/README.md). The study uses a recorded payment and lets you decide whether to share your answers.

## How to run

Download the source or clone this repository. From the project root, with Python 3.11 or newer, run

```sh
python run.py
```

Open [the local checkout](http://127.0.0.1:18479/). Use a recent Chrome or Edge with WebCrypto Ed25519 support. The launcher installs the three pinned dependencies into a local virtual environment when needed. Use `python3` if required on your system. No environment variables, wallet extension, API keys, personal wallet or Node build are needed. If the port is busy, run `python run.py --port 18480`. Keep the server running.

- **Immediate walkthrough** — open [FirstSpend.html](FirstSpend.html) from disk. Select **Replay the failed attempt**. Both invoices in **Merchant view** stay unpaid. Review the higher limit and replay the payment. Only the matching invoice changes to paid. **See Testnet proof** opens the complete recorded history at any point. The recording works offline and cannot send a payment.
- **Live Testnet** — select **New invoice** in the running app. A live run needs internet access, Horizon and Friendbot. Initial wallet setup can take a minute. The shop and buyer use separate tabs. Opening a link and inspecting an invoice never funds a wallet.

## Try two bills with the same price

1. In **Merchant**, leave the amount at 35.00 and choose **Create two at this price**. Note the two different references. Each link expires in an hour.
2. Choose **Open checkout** for one invoice. The buyer has no control over the amount due. Leave the pending payout at 50 DEMO and select **Create demo wallet**. The default wallet starts at 1.00 XLM. Reload before signing to try key recovery.
3. Select **Test a lower limit**. Compare the 0.10 DEMO cap with the live direct-route quote. Sign the deliberate Testnet attempt. At the seeded 0.12 quote it fails. The shop should see **Unpaid · attempt failed**. Use **Verify on Stellar** to check the result. The sponsor pays the network fee on failure.
4. Select **Review a 0.15 DEMO limit**. Verify the amounts and sign. At the same quote, 35 reaches the shop, 14.88 remains as change and 0.12 buys 0.60 XLM for the wallet. Of that, 0.50 supports the new trustline and 0.10 is available.
5. Refresh both tabs. The matching invoice should say **Paid**. The second stays unpaid. Compare the original claim ID on both attempts, verify the receipt from the merchant tab, and save the JSON. If the price changes, trust the displayed ledger result.

## Verify what ran

These are the public Testnet records from our December 25, 2026 browser run. The untouched order is evidence from the local journal at capture time. Stellar can only confirm submitted transactions.

| Order | Testnet evidence | Result |
|---|---|---|
| CM-7C03619C | [50 DEMO payout](https://horizon-testnet.stellar.org/transactions/4e5f2833d4da9784623e056506501cd18c6179604afdf5317dadbc39cdffa140) · [Ledger 6430187](https://horizon-testnet.stellar.org/transactions/bf6dfbb6d4205aad784134f93d7c759cf8156303e61a8e314d9e8ba496da6f56) | 0.10 limit exceeded. All 50 still claimable at this ledger. |
| CM-7C03619C | [Ledger 6430190](https://horizon-testnet.stellar.org/transactions/930307decd5a375e0dd3904e19591d259db5b6f7e662a167c9438ffb2142d950) | Same claim, 0.15 limit. Merchant received 35. Buyer kept 14.88 plus 0.60 XLM. |
| CM-EBC102C3 | [Second 35.00 order](docs/proof-v2.json) | No attempt in the order book at capture. |
| CM-0A946DC6 | [External 1.04 payment source](https://horizon-testnet.stellar.org/transactions/0ff28490263636f5cd41731396dc246907e2a71c2c92c1947657992fd7dc7e40) · [Ledger 6430212](https://horizon-testnet.stellar.org/transactions/f9c4409aa7eb94e13ddbc070686870738bda9c32502b184fee4a33aeab950cbd) | Already-funded shop received another 0.80. Buyer kept 0.12 DEMO and acquired 0.60 XLM. |

```sh
python run.py --check-ledger
python run.py --test
```

The first command is read-only. [evidence.py](evidence.py) reads the archived terms and checks payout creation, the signed invoice commitment, claim identity and transaction outcomes against Horizon. Testnet history can expire. The second command runs the offline suite. Node 22 or newer is needed for the additional cross-SDK and wallet tests. See [testing and evidence](docs/ENGINEERING.md) for ten browser journeys and recapture instructions.

## An existing wallet and a returnable payout

We created a disposable Testnet account with 1.15 XLM before starting checkout. Separate accounts issued 1.04 DEMO claims with timed recovery. The same buyer and fee sponsor handled both purchases. [Read the public evidence](docs/wallet-proof.json) or run `python run.py --check-wallet` for a read-only verification.

| Testnet record | What happened |
|---|---|
| [First purchase · 6443480](https://horizon-testnet.stellar.org/transactions/e2eb5cf10280e64a5b36f7b2c7dbb4fc4793a5a1506273e949914f6e44c5d0bd) | The wallet had 0.15 XLM available. The shop received 0.96 DEMO. Buying the missing 0.35 XLM cost 0.07 DEMO under a signed 0.08 limit. The buyer retained 0.01 DEMO. |
| [Next purchase · 6443483](https://horizon-testnet.stellar.org/transactions/9733685d5d01e910976c7d0e64271e41fae55de1e0581d4abeedc6810c976771) | A new payout paid the full 1.04 bill. The buyer kept the existing trustline and purchased no additional XLM. |
| [Sender recovered · 6443498](https://horizon-testnet.stellar.org/transactions/e9d4d8d93245e32fbd18362cb9c2422a72c210ea5913f177d6cececcb7a502a9) | We let a third quote expire. The sender recovered the payout. The app declined a new quote and the order stayed unpaid in the local journal. |

[exercise.py](exercise.py) checks each draft using the browser verifier in Node. A separate SDK key signed on Testnet. For a fresh run use `python exercise.py --run my-test.json` in the project Python environment with Node 22+ installed. This creates public Testnet transactions and waits for the recovery time. Use a new output filename. The extension adapter was tested with a simulated wallet bridge. We have no independent extension trial or participant results.

**Optional wallet connection.** In the local checkout, select **Connect Varial (Freighter)** with an active, dedicated Testnet account. Use a single signing key and the Testnet network. FirstSpend reads public balances, reserve obligations and selling liabilities. It requests a wallet signature only after review. The demo issuer changes on restart. Only that issuer's DEMO is supported. No secret key input is needed.

## Bring a separate payout

On a fresh 0.80 invoice, choose **Wallet and payout options → Use an external DEMO payout**. Keep the 1.04 payout size. Create the wallet, then select **Show the sender command**. Run the displayed command in another terminal from this directory. If the launcher installed a virtual environment, use `.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS/Linux in place of `python`. Paste only the resulting claim ID.

[external_payout.py](external_payout.py) uses a separate disposable account and buys DEMO on Testnet. It never calls the checkout server. The buyer must be eligible immediately. The optional second claimant must sponsor the payout and may reclaim only after an absolute deadline. FirstSpend expires the signed quote before that deadline. The sender command uses a 24-hour return condition and drops its key on exit. To actually return a payout, use the exercise above or append `--return-after 60 --reclaim` to the basic command without a previous delay flag and keep the process running. No arbitrary assets or mainnet funds are supported.

## Who needs this?

The intended first integrator is a Stellar wallet that already receives pending deposits. Its customer has an invoice due before they have claimed the asset. FirstSpend makes the merchant payment, opening the trustline, claiming the payout and handling change one decision. Existing tools already support [automatic trustlines on claim](https://lobstr.freshdesk.com/support/solutions/articles/151000007282-what-are-claimable-balances-and-how-can-i-claim-a-pending-payment-on-lobstr-) and [funding reserves with tokens](https://github.com/cavos-labs/reserve). Our contribution is the invoice-bound checkout and two-sided verification, including failure and retry.

Our [public USDC snapshot](docs/market-snapshot.json) found 2,001 outstanding balances with a 1.04 USDC median. Only two of 40 nonrandomly sampled destinations appeared short of reserve and a trustline. A [separate short window](docs/behavior.md) found no eligible Circle USDC claims, so an onward-payment rate could not be estimated. Neither observation establishes demand. We have no pilot results or partner endorsements. [Run the matched pilot](docs/PILOT.md) with the [offline worksheet](docs/Pilot.html).

## Boundaries

The server supplies the demo shop, issuer, temporary reserve sponsor and test offers. Horizon quotes a live route against seeded liquidity. Sponsor fees and artificial token prices are illustrative. The buyer trusts the served code and merchant identity. The server runs on loopback. QR links on localhost work on that computer. The [engineering notes](docs/ENGINEERING.md) cover private HTTPS use, key recovery, failure states and production gaps.

Run `python export.py` to rebuild the offline checkout from the recorded proof. The single HTML file includes the Cedar Market artwork and both local fonts, [Hanken Grotesk](web/vendor/LICENSE-HankenGrotesk.txt) and [Geist Mono](web/vendor/LICENSE-GeistMono.txt). Neither font requires a network request.

The [matched comparison](docs/COMPARISON.md) covers both a split and a batched ordinary wallet route. A wallet that already batches the operations can also get to one buyer signature when funded. We measured transaction structure only.

The original project uses the [MIT license](LICENSE). The [bundled Stellar SDK](web/vendor/stellar-sdk-source.txt), [Varial SDK](web/vendor/varial-sdk-source.txt), the two checkout fonts and the legacy [Inter](web/vendor/LICENSE-Inter.txt) font retain their own licenses.
