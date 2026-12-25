# How often does a claim lead directly to a payment?

**The observed window gives no estimate.** Of 30 successful claim operations across 79 eligible ledgers, none involved Circle USDC. The denominator for the onward-payment rate is zero. No conclusions about adoption follow from this sample.

| Public network observation | Result |
|---|---|
| Successful operations read | 29,000 |
| Operations retained across 89 complete ledgers | 28,606 |
| Direct Circle USDC payments to another account in those 89 ledgers | 189 |
| Eligible claim window on December 25, 2026 UTC | 04:54:45 to 05:01:15 |
| End of follow-up | 05:02:05 UTC |
| Successful claims of any asset in the eligible window | 30 |
| Circle USDC claims in the eligible window | 0 |
| Estimated share followed by prompt payment | Undefined |

The [earlier snapshot](market-snapshot.json) counted pending balances, which may have accumulated over a long time. The new study asks how often recipients actually claim and then transfer in a short interval. A stock of outstanding balances cannot answer that question.

## Method

The study reads 145 consecutive pages of 200 [successful public Stellar operations](https://developers.stellar.org/docs/data/apis/horizon/api-reference/list-all-operations) in descending order from a fixed cutoff. It drops the oldest partial ledger. It keeps the ten newest complete ledgers for follow-up only. [Stellar’s operation IDs](https://github.com/stellar/go-stellar-sdk/blob/main/toid/main.go) establish ledger and within-ledger order.

For each eligible claim, read its [claim effect](https://github.com/stellar/go-stellar-sdk/blob/main/protocols/horizon/effects/main.go) and match both the code and Circle issuer in [behavior.json](behavior.json). Count a match if the same source then sends a successful direct payment of that asset to another account, later in the claim ledger or within the next ten ledgers. Count each claim once and track same-transaction matches separately.

This is a short, nonrandom window on December 25. A later payment cannot establish that the claimant used those specific funds, bought goods, was a person, needed a reserve top-up or wanted this checkout. One payment can follow multiple claims. Path payments, contract transfers, account-internal transfers and later uses are outside the measure. These counts cannot substitute for [observed volunteer behavior](PILOT.md).

## Reproduce

Run `python docs/behavior.py` from the repository with Python 3.11 or later. The read-only study uses the stored cutoff and pauses between requests. It requires public Horizon history to remain available. A new collection timestamp is expected. To examine a different window, use `python docs/behavior.py --recent` once. The script limits effect lookups to 75 claims and prints aggregate JSON only. It does not save account identifiers, operation IDs, transaction hashes or individual records.
