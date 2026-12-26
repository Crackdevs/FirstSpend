/* Local, offline authorization for the disposable Testnet buyer.
 * The sponsor's sequence is variable. All operations and signer roles are fixed
 * by the local session and the invoice the buyer reviewed in this tab.
 * No navigation or network read is needed during signing.
 */
(() => {
  'use strict';

  function insist(ok, message) {
    if (!ok) throw new Error(message);
  }

  function sdk() {
    insist(window.StellarSdk, 'Stellar verifier unavailable. Reload before signing.');
    return window.StellarSdk;
  }

  function firstSpendAddress(rawHex) {
    insist(
      typeof rawHex === 'string' && /^[a-f0-9]{64}$/i.test(rawHex),
      'Invalid local buyer key.'
    );
    const bytes = Uint8Array.from(rawHex.match(/../g), (pair) => parseInt(pair, 16));
    return sdk().StrKey.encodeEd25519PublicKey(bytes);
  }

  function cents(amount) {
    insist(
      typeof amount === 'string' && /^(?:0|[1-9]\d?)\.\d{2}$/.test(amount),
      'Expected a DEMO amount with two decimal places.'
    );
    return Number(amount.replace('.', ''));
  }

  function units(cost) {
    insist(
      typeof cost === 'string' && /^0(?:\.\d{1,7})?$/.test(cost),
      'Expected a valid conversion quote.'
    );
    return Number((cost.split('.')[1] || '').padEnd(7, '0'));
  }

  function hex(bytes) {
    return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  }

  function native(value) {
    insist(typeof value === 'string' && /^\d+\.\d{7}$/.test(value), 'Invalid XLM amount.');
    return BigInt(value.replace('.', ''));
  }

  // Derive the destination amount separately from the envelope or quote.
  function requiredXlm(state, change) {
    if (!state.existing) {
      insist(!state.hasLine, 'A disposable account cannot already hold this asset.');
      return state.funded || change === 0 ? 0n : change <= 15 ? 5000000n : 6000000n;
    }
    const base = native(state.baseXlm);
    const free = native(state.openingXlm) - native(state.minimumXlm) - native(state.sellingXlm);
    insist(base > 0n && base <= 5000000n && free === native(state.availableXlm) &&
      typeof state.hasLine === 'boolean' && state.funded === (state.hasLine || free >= base),
      'The reserve information does not match this account.');
    return state.funded || change === 0 ? 0n : base - free;
  }

  async function verifyPayment(prepared, state, order, cap) {
    const { Account, Asset, Memo, Networks, Operation, StrKey, TransactionBuilder } = sdk();
    const { xdr, hash, expires, cost } = prepared;
    const { buyer, shop, issuer, sponsor, claim } = state;
    const { id, amount: invoice, expires: deadline } = order;
    insist(state.network === 'stellar:testnet', 'Only the Stellar Testnet demo is supported.');
    insist(typeof state.funded === 'boolean', 'Invalid reserve setting.');
    const funded = state.funded;
    insist(
      typeof id === 'string' &&
        /^[a-f0-9]{32}$/.test(id) &&
        order.shop === shop &&
        order.issuer === issuer,
      'This invoice does not match the Testnet shop and asset.'
    );
    const addresses = [buyer, shop, issuer, sponsor];
    insist(
      new Set(addresses).size === 4 &&
        addresses.every(
          (address) => typeof address === 'string' && StrKey.isValidEd25519PublicKey(address)
        ),
      'Invalid Testnet account roles.'
    );
    insist(
      typeof claim === 'string' && /^00000000[a-f0-9]{64}$/.test(claim),
      'Invalid claim reference.'
    );
    const total = cents(state.total);
    const due = cents(invoice);
    const exact = total === due;
    insist(due > 0 && due <= total && total <= 5000, 'Invoice exceeds the supported payout.');
    const change = total - due;
    const needed = requiredXlm(state, change);
    if (prepared.xlm !== undefined || state.existing)
      insist(native(prepared.xlm) === needed, 'The amount of XLM changed.');
    if (funded || exact) {
      insist(cap === null && units(cost) === 0, 'This payment must never convert DEMO to XLM.');
    } else {
      const maximum = Math.min(15, change);
      const deliberate = cap === '0.10' && change > 15;
      insist(deliberate || cap === (maximum / 100).toFixed(2), 'Unexpected conversion ceiling.');
      // The quote is informational. The signed sendMax bounds the actual cost.
      const price = units(cost);
      insist(price > 0 && price <= maximum * 100000, 'The quote is outside the checkout limit.');
      insist(
        !deliberate || price > units(cap),
        'The current quote fits this test limit. A payment could go through.'
      );
    }

    const now = Math.floor(Date.now() / 1000);
    if (state.reclaimAt !== undefined || state.reclaimer !== undefined) {
      insist(state.external === true && Number.isSafeInteger(state.reclaimAt) &&
        expires < state.reclaimAt && state.reclaimer !== buyer &&
        StrKey.isValidEd25519PublicKey(state.reclaimer),
        'The payment could overlap the sender’s recovery window.');
    }
    insist(
      Number.isSafeInteger(expires) &&
        expires > now &&
        expires <= now + 300 &&
        Number.isSafeInteger(deadline) &&
        expires <= deadline,
      'Transaction window expired or invalid. Request a fresh checkout.'
    );
    insist(
      typeof xdr === 'string' && xdr.length > 0 && xdr.length <= 4096,
      'Invalid transaction envelope.'
    );
    const network = Networks.TESTNET;
    const offered = TransactionBuilder.fromXdr(xdr, network);
    insist(
      offered.source === sponsor && /^\d+$/.test(offered.sequence) && BigInt(offered.sequence) > 0n,
      'Unexpected fee payer or sequence.'
    );

    // Rebuild the entire unsigned envelope instead of matching selected fields.
    // Exact equality also rules out extra signatures and preconditions. Recompute
    // the memo from the reviewed invoice independently of any prepared fields.
    const payload = [
      'firstspend:v2',
      'stellar:testnet',
      id,
      shop,
      'DEMO',
      issuer,
      invoice,
      deadline,
    ].join('|');
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(payload));
    const source = new Account(sponsor, (BigInt(offered.sequence) - 1n).toString());
    const builder = new TransactionBuilder(source, {
      fee: '1000',
      networkPassphrase: network,
    })
      .setTimebounds(0, expires)
      .addMemo(Memo.hash(hex(new Uint8Array(digest))));
    const asset = new Asset('DEMO', issuer);
    if (!funded)
      builder.addOperation(Operation.beginSponsoringFutureReserves({ sponsoredId: buyer }));
    if (!state.hasLine) builder.addOperation(Operation.changeTrust({ asset, source: buyer }));
    if (!funded) builder.addOperation(Operation.endSponsoringFutureReserves({ source: buyer }));
    builder.addOperation(Operation.claimClaimableBalance({ balanceId: claim, source: buyer }));
    builder.addOperation(
      Operation.payment({ destination: shop, asset, amount: invoice, source: buyer })
    );
    if (exact && !state.hasLine) {
      builder.addOperation(Operation.changeTrust({ asset, limit: '0', source: buyer }));
    } else if (!funded) {
      builder.addOperation(
        Operation.pathPaymentStrictReceive({
          sendAsset: asset,
          sendMax: cap,
          destination: buyer,
          destAsset: Asset.native(),
          destAmount: '0.' + String(needed).padStart(7, '0'),
          path: [],
          source: buyer,
        })
      );
      builder.addOperation(Operation.revokeTrustlineSponsorship({ account: buyer, asset }));
    }

    const expected = builder.build();
    insist(
      expected.toXdr() === xdr,
      'Transaction differs from the reviewed payment. Signing stopped.'
    );
    insist(
      hash === hex(expected.hash()),
      'Transaction hash does not match the Stellar Testnet payment.'
    );
    return true;
  }

  window.firstSpendAddress = firstSpendAddress;
  window.verifyPayment = verifyPayment;
})();
