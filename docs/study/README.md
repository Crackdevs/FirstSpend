# FirstSpend checkout study

[Try the two-minute study](https://crackdevs.github.io/FirstSpend/test/) · [Inspect the Testnet evidence](../proof-v2.json)

**Research question.** Do people who have actually received an expected claimable payment need to pay for something that day? What happened when they tried? Can they tell what happened after a payment stopped?

This is an optional study of a recorded Testnet checkout. It asks about the most recent real experience before showing the failure. Participants can review a higher limit, leave the payment unclaimed or stop. The recorded merchant, quote and receipt come from the same data as the [public replay](https://crackdevs.github.io/FirstSpend/). No real wallet, payment, signature or login is involved. The study has no submission endpoint.

## What leaves the device

The page holds choices in memory. A participant can clear the tab or copy a preview and send it privately to the original recruiter. The page makes no automatic answer submissions. Hosting providers can see page requests. Following an external link opens another site. A chat reply identifies the sender to the recipient. Clearing the tab cannot retract messages or clear the clipboard.

Keep chat handles, response codes and free text out of the repository. Use combined counts only. Never request addresses, keys, screenshots or transaction IDs. Invite a participant back once only if they selected that option. Delete working notes when the entry is finalized and remove withdrawn results from the counts.

## How to interpret a reply

| Fields | Interpretation |
| --- | --- |
| Study ID | Random per page load. Deduplicate both repeated IDs and repeated senders. This cannot authenticate a participant. |
| role, use, seen | Separate recent Mainnet claim recipients from direct-payment users, people who only received unsolicited tokens, Testnet users and others. Report builders separately. Check previous exposure before counting first attempts. |
| need, action, block | For expected Mainnet claims in the last 90 days only. A same-day bill differs from a transfer or cash-out. Record smooth experiences too. |
| path, seconds | The person chose to replay the retry, leave or stop. A reviewed prefix means they opened the higher limit before leaving or stopping. Elapsed time includes interruptions. |
| pending, shop, change, cost | Recall after leaving the screen. The first attempt preserved 50 DEMO. Only those who retried saw the shop get 35 and the buyer keep 14.88 after buying XLM. Count unsure answers in the denominator. |
| why, prefer, issue, again | Reason for stopping, stated preference, concern and permission for one follow-up. Tally actual return visits separately. |

Use a person's first valid reply once. Exclude internal testing. Show both the number of replies and the qualifying subgroup for each result. Silence is unknown. People self-select and may edit the reply. The same-day question is retrospective and the demo tests only one bill size at a controlled price. These numbers cannot establish prevalence, speed improvements, repeat usage or willingness to pay. Run the [matched Testnet protocol](../PILOT.md) separately for comparisons with another wallet.

## Rebuild and check

From the project root with Python 3.11 or newer, run the following. The preview directory contains only two static files.

```sh
python -c "from pathlib import Path; Path('../study-preview').mkdir(exist_ok=True)"
python -B docs/study/build.py ../study-preview/index.html
python -c "import shutil; shutil.copyfile('docs/study/check.html','../study-preview/check.html')"
python -m http.server 18493 --bind 127.0.0.1 --directory ../study-preview
```

Open [the local checks](http://127.0.0.1:18493/check.html) over HTTP. Six synthetic journeys check layout, branching, receipt review and clearing. No replies are sent. Deploy only the generated `index.html` under `test/` on the static site. The normal checkout stays at the root.
