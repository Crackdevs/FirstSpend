// Node has WebCrypto but no IndexedDB. Exercise the explicit in-memory mode.
'use strict';
const assert = require('node:assert/strict');
global.window = global;
global.isSecureContext = true;
global.indexedDB = undefined;
require('../web/wallet.js');

(async () => {
  const token = 'c0'.repeat(32);
  const digest = 'fe'.repeat(32);
  await assert.rejects(FSWallet.create('too short'));
  assert.equal(await FSWallet.load(token), null);
  const wallet = await FSWallet.create(token);
  assert.equal(wallet.persistent, false);
  assert.equal(wallet.privateKey.extractable, false);
  await assert.rejects(crypto.subtle.exportKey('pkcs8', wallet.privateKey));
  await assert.rejects(FSWallet.create(token));
  const restored = await FSWallet.load(token);
  assert.equal(restored.publicKey, wallet.publicKey);
  assert.equal(await FSWallet.load('01'.repeat(32)), null);
  await assert.rejects(FSWallet.sign(restored, 'wrong hash'));
  await assert.rejects(FSWallet.sign({ ...restored, expires: 1 }, digest));
  const signature = await FSWallet.sign(restored, digest);
  const publicKey = await crypto.subtle.importKey(
    'raw',
    Buffer.from(wallet.publicKey, 'hex'),
    { name: 'Ed25519' },
    false,
    ['verify']
  );
  assert.ok(
    await crypto.subtle.verify(
      { name: 'Ed25519' },
      publicKey,
      Buffer.from(signature, 'hex'),
      Buffer.from(digest, 'hex')
    )
  );
  await FSWallet.forget(token);
  assert.equal(await FSWallet.load(token), null);
  await assert.rejects(FSWallet.sign(restored, digest));
  console.log('passed');
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
