# What does combining the checkout actually save?

In the funded example, a two-step wallet plan needs two separate buyer signatures. FirstSpend needs one buyer signature and a sponsor signature. A wallet that already combines all three operations can also use one buyer signature. The stronger reason to try FirstSpend is the ability to cover a missing reserve under a signed limit and tie payment to one specific invoice.

This is an **offline engineering exercise**. It measures transaction structure. No people, wallet apps, network requests or payments were involved. It supplies no evidence of time saved, usability, demand or actual wallet prompts.

## Matched scenarios

[The test](../tests/test_comparison.py) checks two payouts at two opening balances. It creates new in-memory keys for each of the four scenarios. The alternative routes within a scenario use the same synthetic claim, issuer, destination and buyer. The envelopes have expired time bounds and never leave the test process.

| Payout | Bill | DEMO left before any conversion | Minimum DEMO left if 0.15 is converted |
|---|---|---|---|
| 1.04 | 0.80 | 0.24 | 0.09 |
| 50.00 | 35.00 | 15.00 | 14.85 |

Both accounts start with zero spendable DEMO, no trustline, no liabilities and no other reserve obligations. The fixture uses a 0.50 XLM base reserve, giving a 1.00 XLM account minimum and 0.50 XLM more for the new trustline. At 1.60 XLM the buyer can cover both the new reserve and the modeled fee bids. At 1.00 XLM the buyer cannot cover either without help.

## What the signed envelopes contain

| Route | Transactions | Operations | Buyer signatures | Sponsor signatures | Reserve coverage |
|---|---:|---:|---:|---:|---|
| Receive, then pay | 2 | 2 + 1 | 2 | 0 | Sufficient at 1.60 XLM only |
| Unsponsored combined payment | 1 | 3 | 1 | 0 | Sufficient at 1.60 XLM only |
| FirstSpend at 1.60 XLM | 1 | 3 | 1 | 1 | Covered by the buyer |
| FirstSpend at 1.00 XLM | 1 | 7 | 1 | 1 | Requires sponsorship and an affordable conversion route |

Counts describe the complete planned route. A low-balance wallet could stop before requesting any signature. A signature count cannot tell us how many screens a person saw. Each retry would require another signed attempt.

The two-step wallet opens a trustline and claims the payout in its first transaction. A second transaction pays the shop. The combined control puts the same three operations in one transaction. Neither model assumes a separate transaction just to open the trustline. Neither implements a specific wallet product.

FirstSpend uses the actual [checkout builder](../engine.py) and [reserve policy](../reserves.py). The sponsor pays the network fee on both balances. With enough reserve, the buyer opens the trustline, claims and pays. With a shortfall, temporary sponsorship supports the trustline until the transaction converts part of the payout to XLM and releases the sponsorship.

For an existing 1.00 XLM account the target is the exact 0.50 XLM gap. The disposable demonstration account targets 0.60 XLM for these two examples, including a 0.10 XLM buffer. Both use a maximum of 0.15 DEMO. The buyer keeps the converted XLM. The cap is a spending limit, and the actual conversion cost depends on the available offers. The exercise never obtains a quote or assumes settlement.

All plans use a fee bid of 1,000 stroops per operation. The two unsponsored routes bid a total of 0.0003 XLM each. FirstSpend bids 0.0003 XLM when funded or 0.0007 XLM when the seven-operation route is needed. Actual ledger charges can differ. Setup, payout creation and funding a sponsor are outside the comparison.

## Reproduce

From the repository root, run `python run.py --test`. After dependencies are installed, the focused command in that environment is `python -m unittest discover -s tests -p test_comparison.py -v`. The four matched scenarios run as subtests. The test decodes the serialized Stellar transactions, checks each signature with its public key and inspects operation order, amounts, claim identity, fee bids, sources, invoice commitment and conversion limits.

Keep these results separate from the [volunteer study](PILOT.md). Questions about actual approvals, completion, comprehension and preference require observed users.
