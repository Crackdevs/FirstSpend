# Can a pending payout pay the bill?

**Study plan only. No volunteers have been enrolled and no results are included.** Open [Pilot.html](Pilot.html) locally in a browser for an offline timer and two CSV exports. [pilot.csv](pilot.csv) is a blank copy of the observation schema. The timer has no network access. The two wallets used in the actual tasks require Stellar Testnet.

## Why these amounts?

The [December 24, 2026 snapshot](market-snapshot.json) found 2,001 outstanding USDC balances with a median of 1.04 USDC. In a nonrandom sample of 40 destinations, 36 appeared to have sufficient XLM for a missing trustline. Two appeared short, one had a trustline and one account was absent. These observations cannot establish demand or explain why a balance is pending. The 1.04 DEMO condition tests a similar nominal size. DEMO has no cash value.

| Pending payout | Invoice | No conversion | Conversion at the illustrative 0.12 DEMO price |
|---|---|---|---|
| 1.04 DEMO | 0.80 DEMO | 0.24 DEMO left | 0.12 DEMO left and 0.60 XLM acquired |
| 50.00 DEMO | 35.00 DEMO | 15.00 DEMO left | 14.88 DEMO left and 0.60 XLM acquired |

Use the confirmed amounts. Prices can change. In the 1.00 XLM condition, 0.50 of the acquired XLM supports the trustline and 0.10 is additional spendable XLM.

## Enroll volunteers

Recruit people familiar with a Stellar wallet. Aim for five in each group. Assign each person to one group only, alternating groups as volunteers arrive. If only five people can participate, prioritize the funded comparison and label any smaller group exploratory.

* **A · 1.60 XLM per wallet.** Compare time and approvals with matched starting balances.
* **B · 1.00 XLM per wallet.** Compare feasibility and reasons for failure. Keep this group separate. Exclude its times from speed comparisons.

Read this aloud before recording anything.

> We’re testing a checkout. We’ll time four tasks and record outcomes without names. These use temporary wallets and valueless test tokens. Transactions are public on Stellar Testnet. You can stop or ask us to erase your study records. We can’t erase ledger history. May we proceed?

Respect refusals. Use disposable accounts only. Collect no names, keys, addresses, recordings or transaction identifiers in the study file. Use one timer tab for all sessions in a batch. The tool assigns A01, B01 and so on. A fresh tab starts a new batch. Keep that page out of the volunteer’s view.

## Match the starting conditions

1. Use the same device, connection, ordinary wallet version and FirstSpend build for each matched comparison. Document the two versions and device type separately for the whole batch. Choose a Testnet wallet that supports pending balances. Check its setup in advance.
2. Open the local FirstSpend merchant view. Use one server run so the DEMO issuer and shop remain fixed. Create a fresh invoice for each FirstSpend trial. Present the ordinary wallet with the same merchant name, destination and amount on a separate bill. Supply a copyable destination. A direct wallet payment has no FirstSpend reference and will not settle a FirstSpend invoice.
3. Prepare fresh, distinct buyer accounts before each trial. Both routes must have the assigned opening XLM balance, zero spendable DEMO, no DEMO trustline, and one unconditional claim of the assigned amount from the same issuer. Use a controlled Testnet setup account to create an ordinary wallet account at the exact balance. A default faucet balance would break the comparison.
4. For FirstSpend, use live mode and the assigned payout and balance. For a separate ordinary account on this Testnet market, the facilitator can use the project’s independent payer after the first live wallet has initialized the market. Run `python external_payout.py --buyer G... --issuer G... --amount 1.04` from the repository with the installed dependencies. Substitute the disposable buyer and issuer public addresses and the assigned payout. Verify each claim before presenting the task.
5. Exclude wallet setup, faucet wait, claim creation and account imports from timing. Leave the wallet at its normal starting screen with the task available. Preserve ordinary fees and normal wallet prompts. FirstSpend subsidizes fees and uses a prepared payment link. Report those differences.
6. If the setup cannot be matched, end early and report the limitation separately. Do not invent a reserve failure for an unsupported setup. No replays, deliberate failure scenarios or coached rehearsals enter the comparison.

## Run the four tasks

The timer rotates the following schedules within each group. Each volunteer tries both routes at each payment size. O means ordinary wallet and F means FirstSpend.

| Assignment | First pair | Second pair |
|---|---|---|
| 1 | Small O → F | Large F → O |
| 2 | Small F → O | Large O → F |
| 3 | Large O → F | Small F → O |
| 4 | Large F → O | Small O → F |

Repeat from assignment 1. Use a fresh account and bill each time. Read the prompt shown by the timer without naming a preferred route.

> You have a pending payout of 1.04 DEMO. Pay Cedar Market 0.80 DEMO. Tell me when you’re done.

Start when revealing the task. Stop at visible confirmation, an explicit block or abandonment. The timer ends at 120 seconds. Allow people to stop at any time. Count each approval for a transaction, including adding an asset or claiming funds. Record any help. If a payment may be pending, check the original transaction before taking any other action.

* **Outcome.** Use the reserve-block category only for explicit insufficient XLM or reserve messages. Distinguish unsupported functionality, user abandonment, uncertain settlement and other failures. A payment can settle after the time limit. Keep the timeout and record actual settlement separately.
* **Independent check.** For FirstSpend verify the order receipt from the shop. For the ordinary wallet check the specific successful Testnet transaction for the correct sender, destination, amount and DEMO issuer. A shop’s total balance alone proves too little. Mark unknown when verification is inconclusive.
* **Comprehension.** Ask who was paid, what happened to the pending payout and what remained. Score yes only when all match the evidence, including any conversion. Score unknown when the outcome remains unclear. Record the first observed confusion before offering help.
* **Preference.** After the second trial for a given amount ask which route they would choose for that bill. Accept either, neither or uncertainty. Ask separately when they last needed to spend an incoming payment immediately. Keep any qualitative findings anonymous and separate.

## Analyze and export

Use **Export observations** and **Export paired summary** between sessions. Data remains only in memory until exported. Closing or refreshing loses unsaved records. Withdrawal removes a volunteer’s rows in the current tab. Remove their data from previous exports as well.

The summary groups by starting XLM and payout. Each complete pair has both routes for one volunteer and one bill size. Incomplete pairs are counted separately. Report raw counts of confirmed payments, explicit reserve blocks, correct explanations and preferences. Retain all failures and unknowns. A completion requires both visible confirmation and an independently verified payment.

For group A, compute ordinary minus FirstSpend for each pair completed on both routes without help. Report the median time and approval differences and the number of qualifying pairs. A positive difference favors FirstSpend. Group B measures feasibility only. Blank medians indicate no qualifying pairs or a measure outside the study plan. Check the raw file for ordering effects. Never pool two trials from the same person as independent volunteers.

Treat the pilot as exploratory. Even perfectly successful test transactions cannot demonstrate willingness to adopt. Ask wallet engineers to try the external payout flow independently, describe current alternatives and identify the work needed for a trial. Report negative findings alongside successes.
