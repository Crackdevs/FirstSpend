/* Local checkout only. Varial (formerly Freighter) keeps the private key.
 * verifyPayment establishes the order and every operation before this adapter
 * is called. This layer binds the extension's signature to that exact review. */
(() => {
  'use strict';
  const hex = (bytes) => Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  const validHex = (value) => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
  function requireState(valid, message) {
    if (!valid) throw Error(message);
  }

  // Varial times out detection and address reads itself. Bound the requests
  // that can otherwise leave checkout waiting after a dismissed popup.
  async function waitForWallet(request, timeout = 120000) {
    let timer;
    try {
      return await Promise.race([
        request,
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(Error('Varial timed out. Close any wallet prompt and try again.')), timeout);
        }),
      ]);
    } finally {
      clearTimeout(timer);
    }
  }

  // The public address can be restored without ever opening an extension prompt.
  function resume(publicKey) {
    requireState(validHex(publicKey), 'Invalid saved Testnet public key.');
    return Object.freeze({ publicKey, existing: true, persistent: true });
  }

  async function extension() {
    const api = window.freighterApi;
    const unavailable = 'Open this checkout in a browser with the Varial extension or use a demo wallet.';
    requireState(window.isSecureContext && window.StellarSdk && api, unavailable);
    const state = await api.isConnected();
    requireState(!state.error && state.isConnected, unavailable);
    return api;
  }

  async function checkSelection(api, address) {
    const network = await waitForWallet(api.getNetwork(), 10000);
    requireState(!network.error && network.networkPassphrase === window.StellarSdk.Networks.TESTNET,
      'Switch Varial to Stellar Testnet and try again.');
    const account = await api.getAddress();
    requireState(!account.error && account.address === address,
      'Select the original Testnet account in Varial and try again.');
  }

  async function connect() {
    const api = await extension();
    const { address, error } = await waitForWallet(api.requestAccess());
    const { StrKey } = window.StellarSdk;
    requireState(!error && typeof address === 'string' && StrKey.isValidEd25519PublicKey(address),
      'Varial did not share a Stellar account. Choose a Testnet account to continue.');
    await checkSelection(api, address);
    return resume(hex(StrKey.decodeEd25519PublicKey(address)));
  }

  function reviewed(xdr, hash, signatures) {
    const { Networks, TransactionBuilder } = window.StellarSdk;
    requireState(typeof xdr === 'string' && xdr.length > 0 && xdr.length <= 8192,
      'Invalid transaction envelope.');
    const tx = TransactionBuilder.fromXdr(xdr, Networks.TESTNET);
    requireState(tx.toXdr() === xdr && tx.signatures.length === signatures && hex(tx.hash()) === hash,
      'The transaction differs from the reviewed Testnet payment.');
    requireState(Number(tx.timeBounds?.maxTime) > Math.floor(Date.now() / 1000),
      'This quote expired. Review a fresh quote before signing.');
    return tx;
  }

  async function sign(wallet, unsignedXDR, hashHex) {
    requireState(wallet?.existing && validHex(wallet.publicKey) && validHex(hashHex),
      'Invalid Testnet account or payment reference.');
    const api = await extension();
    const { StrKey, Keypair, Networks } = window.StellarSdk;
    const raw = Uint8Array.from(wallet.publicKey.match(/../g), (byte) => parseInt(byte, 16));
    const address = StrKey.encodeEd25519PublicKey(raw);
    await checkSelection(api, address);
    const tx = reviewed(unsignedXDR, hashHex, 0);
    // FirstSpend uses a separate fee payer. The buyer sources the actual claim and payment.
    requireState(tx.source !== address && ['claimClaimableBalance', 'payment'].every((type) =>
      tx.operations.some((op) => op.type === type && op.source === address)),
      'This payment does not belong to the selected account.');
    const signed = await waitForWallet(api.signTransaction(unsignedXDR, {
      address,
      networkPassphrase: Networks.TESTNET,
    }));
    requireState(!signed.error && signed.signerAddress === address,
      'Varial did not sign with the selected Testnet account.');
    await checkSelection(api, address);
    const returned = reviewed(signed.signedTxXdr, hashHex, 1);
    const buyer = Keypair.fromPublicKey(address);
    const [decorated] = returned.signatures;
    const bytes = decorated.signature.value;
    requireState(hex(returned.signatureBase()) === hex(tx.signatureBase()) &&
      hex(decorated.hint.value) === hex(buyer.signatureHint()) &&
      bytes.length === 64 && buyer.verify(tx.hash(), bytes),
      'The wallet signature could not be verified. Nothing was submitted.');
    return hex(bytes);
  }

  window.FSConnected = Object.freeze({ connect, resume, sign });
})();
