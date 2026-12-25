"""Read-only aggregate of public Stellar operations. No per-account results."""
import argparse
import datetime
import gzip
import json
import time
import urllib.request
import urllib.parse
from collections import Counter
from pathlib import Path
from decimal import Decimal as D
from statistics import median

BASE = 'https://horizon.stellar.org'
ASSET = 'USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN'
ISSUER = ASSET.split(':')[1]
PAGES = 145
WINDOW = 10
MAX_CLAIMS = 75


def get(path, **params):
    time.sleep(.45)
    url = BASE + path + '?' + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={'User-Agent': 'FirstSpend-study/1', 'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(request, timeout=15) as response:
        body = response.read()
        if response.headers.get('Content-Encoding') == 'gzip':
            body = gzip.decompress(body)
        return json.loads(body)


def collect(upper):
    counts = Counter()
    claims = []
    pays = []
    cursor = upper << 32
    timestamps = {}
    for _ in range(PAGES):
        rows = get('/operations', order='desc', limit=200, cursor=cursor)['_embedded']['records']
        if len(rows) != 200:
            raise RuntimeError('Insufficient history')
        for op in rows:
            seq = int(op['paging_token'])
            if seq >= cursor or not op['transaction_successful']:
                raise ValueError('Unexpected operation order or outcome')
            cursor = seq
            ledger = seq >> 32
            timestamps[ledger] = op['created_at']
            counts[ledger] += 1
            if op['type'] == 'claim_claimable_balance':
                claims.append((seq, op['source_account'], op['transaction_hash']))
            elif op['type'] == 'payment' and op.get('asset_code') == 'USDC' and op.get('asset_issuer') == ISSUER and op['from'] != op['to']:
                pays.append((seq, op['from'], op['transaction_hash']))
    lower = min(timestamps) + 1
    eligible = [(seq, owner, tx) for seq, owner, tx in claims if lower <= seq >> 32 < upper-WINDOW]
    if len(eligible) > MAX_CLAIMS or lower >= upper - WINDOW:
        raise RuntimeError('Outside bounded sample')
    amounts = []
    same = onward = 0
    for seq, owner, tx in eligible:
        effects = get('/operations/' + str(seq) + '/effects', limit=200)['_embedded']['records']
        claim, = [r for r in effects if r['type'] == 'claimable_balance_claimed']
        if claim['asset'] != ASSET:
            continue
        if claim['account'] != owner:
            raise ValueError('Effect and operation source differ')
        amounts.append(D(claim['amount']))
        matches = [payment_tx for op, sender, payment_tx in pays
                   if op > seq and (op >> 32) - (seq >> 32) <= WINDOW and sender == owner]
        same += int(tx in matches)
        onward += int(bool(matches))
    return {
        'asset': ASSET,
        'source': BASE + '/operations',
        'collectedUTC': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'pages': PAGES, 'page_size': 200, 'lookahead_ledgers': WINDOW,
        'first_complete_ledger': lower, 'head_exclusive': upper,
        'claim_ledger_max': upper-WINDOW-1,
        'first_eligible_time': timestamps[lower], 'last_eligible_time': timestamps[upper-WINDOW-1],
        'last_followup_time': timestamps[upper-1],
        'successful_operations_in_complete_ledgers': sum(n for seq,n in counts.items() if seq >= lower),
        'direct_USDC_payment_operations_in_complete_ledgers': sum(1 for seq,_,_ in pays if seq>>32 >= lower),
        'eligible_claim_operations_any_asset': len(eligible),
        'eligible_claim_operations_USDC': len(amounts),
        'median_USDC_claim': str(median(amounts)) if amounts else None,
        'USDC_claims_with_later_direct_payment_within_window': onward,
        'USDC_claims_with_later_direct_payment_in_same_transaction': same,
        'immediate_onward_rate': onward / len(amounts) if amounts else None,
    }


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--recent', action='store_true', help='Use the latest public ledger instead of the recorded window.')
    if args.parse_args().recent:
        head = get('/ledgers', limit=1, order='desc')['_embedded']['records'][0]['sequence']
    else:
        report = Path(__file__).with_suffix('.json')
        head = int(json.loads(report.read_text(encoding='utf8'))['head_exclusive'])
    print(json.dumps(collect(head), indent=2))
