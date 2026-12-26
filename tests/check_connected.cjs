// No extension, requests or ledger writes. Disposable SDK keys stand in for Varial.
'use strict';
const assert = require('node:assert/strict');
global.window = global;
global.isSecureContext = true;
global.StellarSdk = require('../web/vendor/stellar-sdk.min.js');
const official = require('../web/vendor/varial-sdk.min.js');
require('../web/connected.js');
const { Account, Asset, Keypair, Networks, Operation, TransactionBuilder } = StellarSdk;
const buyer = Keypair.random();
const other = Keypair.random();
const sponsor = Keypair.random();
const shop = Keypair.random();
const hex = (bytes) => Buffer.from(bytes).toString('hex');
const address = buyer.publicKey();
const publicKey = hex(buyer.rawPublicKey());
const networkPassphrase = Networks.TESTNET;
const fromXdr = (xdr) => TransactionBuilder.fromXdr(xdr, networkPassphrase);

// Exercise the real distribution with a local-only simulated extension bridge.
// This checks that package method names, request fields and response shapes agree.
async function checkBridge(unsigned, hash) {
  const listeners = new Set();
  let requests = 0;
  window.freighterApi = official;
  window.location = { origin: 'https://example.invalid' };
  window.addEventListener = (_, fn) => listeners.add(fn);
  window.removeEventListener = (_, fn) => listeners.delete(fn);
  window.postMessage = (message, origin) => queueMicrotask(() => {
    assert.equal(origin, window.location.origin);
    assert.equal(message.source, 'FREIGHTER_EXTERNAL_MSG_REQUEST');
    // The current SDK spells the response field "messagedId".
    const data = { source: 'FREIGHTER_EXTERNAL_MSG_RESPONSE', messagedId: message.messageId };
    switch (message.type) {
      case 'REQUEST_CONNECTION_STATUS':
        data.isConnected = true;
        break;
      case 'REQUEST_NETWORK_DETAILS':
        data.networkDetails = { network: 'TESTNET', networkPassphrase };
        break;
      case 'REQUEST_ACCESS':
      case 'REQUEST_PUBLIC_KEY':
        data.publicKey = address;
        break;
      case 'SUBMIT_TRANSACTION': {
        ++requests;
        assert.equal(message.accountToSign, address);
        assert.equal(message.networkPassphrase, networkPassphrase);
        assert.equal(message.transactionXdr, unsigned);
        const signed = fromXdr(unsigned);
        signed.sign(buyer);
        data.signedTransaction = signed.toXdr();
        data.signerAddress = address;
        break;
      }
      default:
        assert.fail('Unexpected extension call ' + message.type);
    }
    for (const handle of listeners) handle({ source: window, data });
  });
  const wallet = await FSConnected.connect();
  const sig = await FSConnected.sign(wallet, unsigned, hash);
  assert.equal(sig, hex(buyer.sign(fromXdr(unsigned).hash())));
  assert.equal(requests, 1);
  assert.equal(listeners.size, 0);
}

function invoice(source = address, amount = '0.8') {
  return new TransactionBuilder(new Account(sponsor.publicKey(), '123'), {
    networkPassphrase, fee: '1000',
  })
    .addOperation(Operation.claimClaimableBalance({
      balanceId: '00000000' + '12'.repeat(32), source,
    }))
    .addOperation(Operation.payment({
      destination: shop.publicKey(), amount, source, asset: new Asset('DEMO', other.publicKey()),
    }))
    .setTimeout(120)
    .build();
}

async function run() {
  const wallet = FSConnected.resume(publicKey);
  assert.deepEqual(wallet, { publicKey, existing: true, persistent: true });
  assert.throws(() => FSConnected.resume('bad'));
  assert.ok(Object.isFrozen(wallet));
  await assert.rejects(FSConnected.connect(), /extension/);
  const tx = invoice();
  const unsigned = tx.toXdr();
  const hash = hex(tx.hash());
  const sign = () => FSConnected.sign(wallet, unsigned, hash);
  let calls = 0;
  const mock = {
    isConnected: async () => ({ isConnected: true }),
    requestAccess: async () => ({ address }),
    getAddress: async () => ({ address }),
    getNetwork: async () => ({ network: 'TESTNET', networkPassphrase }),
    signTransaction: async (xdr, opts) => {
      ++calls;
      assert.deepEqual(opts, { address, networkPassphrase });
      assert.equal(xdr, unsigned);
      const signed = fromXdr(xdr);
      signed.sign(buyer);
      return { signedTxXdr: signed.toXdr(), signerAddress: address };
    },
  };
  for (const key of Object.keys(mock)) assert.equal(typeof official[key], 'function', key);
  const set = (changes) => { window.freighterApi = { ...mock, ...changes }; };
  const mainnet = async () => ({ networkPassphrase: Networks.PUBLIC });
  const switched = async () => ({ address: other.publicKey() });
  set({ isConnected: async () => ({ isConnected: false }) });
  await assert.rejects(FSConnected.connect(), /extension/);
  set({ requestAccess: async () => ({ address, error: { code: 1 } }) });
  await assert.rejects(FSConnected.connect(), /did not share/);
  set({ getNetwork: mainnet });
  await assert.rejects(FSConnected.connect(), /Testnet/);
  await assert.rejects(sign(), /Testnet/);
  set({ getAddress: switched });
  await assert.rejects(FSConnected.connect(), /original/);
  await assert.rejects(sign(), /original/);
  set({});
  assert.deepEqual(await FSConnected.connect(), wallet);
  const foreign = invoice(other.publicKey());
  await assert.rejects(FSConnected.sign(wallet, foreign.toXdr(), hex(foreign.hash())), /belong/);
  const preSigned = fromXdr(unsigned);
  preSigned.sign(buyer);
  await assert.rejects(FSConnected.sign(wallet, preSigned.toXdr(), hash), /differs/);
  await assert.rejects(FSConnected.sign(wallet, unsigned, 'ee'.repeat(32)), /differs/);
  assert.equal(calls, 0);
  const signature = await sign();
  assert.match(signature, /^[a-f0-9]{128}$/);
  assert.equal(signature, hex(buyer.sign(tx.hash())));
  assert.equal(calls, 1);
  for (const change of [{ getAddress: switched }, { getNetwork: mainnet }]) {
    set({ signTransaction: async (...args) => {
      Object.assign(window.freighterApi, change);
      return mock.signTransaction(...args);
    } });
    await assert.rejects(sign(), /original|Testnet/);
  }
  set({ signTransaction: async () => ({ error: { code: 1 } }) });
  await assert.rejects(sign(), /did not sign/);
  set({ signTransaction: async () => ({ signerAddress: other.publicKey(), signedTxXdr: preSigned.toXdr() }) });
  await assert.rejects(sign(), /did not sign/);
  for (const test of ['changed amount', 'wrong key', 'wrong network', 'two signatures', 'bad signature']) {
    set({ signTransaction: async () => {
      const altered = test === 'changed amount' ? invoice(address, '0.9')
        : TransactionBuilder.fromXdr(unsigned, test === 'wrong network' ? Networks.PUBLIC : networkPassphrase);
      altered.sign(test === 'wrong key' ? other : buyer);
      if (test === 'two signatures') altered.sign(sponsor);
      if (test === 'bad signature') altered.signatures[0].signature.value[0] ^= 1;
      return { signedTxXdr: altered.toXdr(), signerAddress: address };
    } });
    await assert.rejects(sign(), /differs|signature/, test);
  }
  await checkBridge(unsigned, hash);
  console.log('passed');
}
run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
