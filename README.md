# FirstSpend

**Spend it while it’s pending.** Pay a shop straight from a pending Stellar payout, even when the wallet has no spare XLM for a new trustline. The buyer reviews one transaction per attempt. If the conversion exceeds the signed limit, the shop gets zero and the claim survives.

[![FirstSpend illustrated Testnet walkthrough](docs/cover.png)](docs/FirstSpend.mp4)

[Try the interactive replay](https://crackdevs.github.io/FirstSpend/) · [Watch the 58-second walkthrough](https://crackdevs.github.io/FirstSpend/FirstSpend.mp4) · [Open the evidence](docs/proof-v2.json) · [Get the single-file replay](https://github.com/Crackdevs/FirstSpend/raw/refs/heads/main/FirstSpend.html)

Built for **Stellar Hacks Full Orbit**. The merchant is fictional. All transactions in this demo use disposable Stellar Testnet accounts and a valueless asset called DEMO. The silent video illustrates a verified run.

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

The first command is read-only. [evidence.py](evidence.py) reads the archived terms and checks payout creation, the signed invoice commitment, claim identity and transaction outcomes against Horizon. Testnet history can expire. The second command runs the offline suite. Node 22 or newer is needed for the additional cross-SDK and wallet tests. See [testing and evidence](docs/ENGINEERING.md) for seven browser journeys and recapture instructions.

## Bring a separate payout

On a fresh 0.80 invoice, choose **Wallet and payout options → Use an external DEMO payout**. Keep the 1.04 payout size. Create the wallet, then select **Show the sender command**. Run the displayed command in another terminal from this directory. If the launcher installed a virtual environment, use `.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS/Linux in place of `python`. Paste only the resulting claim ID.

[external_payout.py](external_payout.py) uses a separate disposable account, buys DEMO on Testnet and creates its own unconditional claim. It never calls the checkout server. The invoice accepts only this demo issuer, a single unconditional claimant and the chosen amount. The app has no arbitrary-asset or mainnet support.

## Who needs this?

The intended first integrator is a Stellar wallet that already receives pending deposits. Its customer has an invoice due before they have claimed the asset. FirstSpend makes the merchant payment, opening the trustline, claiming the payout and handling change one decision. Existing tools already support [automatic trustlines on claim](https://lobstr.freshdesk.com/support/solutions/articles/151000007282-what-are-claimable-balances-and-how-can-i-claim-a-pending-payment-on-lobstr-) and [funding reserves with tokens](https://github.com/cavos-labs/reserve). Our contribution is the invoice-bound checkout and two-sided verification, including failure and retry.

Our [public USDC snapshot](docs/market-snapshot.json) found 2,001 outstanding balances with a 1.04 USDC median. Only two of 40 nonrandomly sampled destinations appeared short of reserve and a trustline. A [separate short window](docs/behavior.md) found no eligible Circle USDC claims, so an onward-payment rate could not be estimated. Neither observation establishes demand. We have no pilot results or partner endorsements. [Run the matched pilot](docs/PILOT.md) with the [offline worksheet](docs/Pilot.html).

## Boundaries

The server supplies the demo shop, issuer, temporary reserve sponsor and test offers. Horizon quotes a live route against seeded liquidity. Sponsor fees and artificial token prices are illustrative. The buyer trusts the served code and merchant identity. The server runs on loopback. QR links on localhost work on that computer. The [engineering notes](docs/ENGINEERING.md) cover private HTTPS use, key recovery, failure states and production gaps.

Run `python export.py` to rebuild the offline checkout from the recorded proof. The single HTML file includes the Cedar Market artwork and both local fonts, [Hanken Grotesk](web/vendor/LICENSE-HankenGrotesk.txt) and [Geist Mono](web/vendor/LICENSE-GeistMono.txt). Neither font requires a network request.

The original project uses the [MIT license](LICENSE). The [bundled Stellar SDK](web/vendor/stellar-sdk-source.txt), the two checkout fonts and the legacy [Inter](web/vendor/LICENSE-Inter.txt) font retain their own licenses.
