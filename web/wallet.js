/* Disposable Testnet keys. Only the browser's non-exportable CryptoKey is
 * persisted. The server session token stays outside the key database. */
(() => {
  'use strict';
  const lifetime = 24 * 60 * 60 * 1000;
  const storeName = 'buyers';
  const volatile = new Map();
  const handles = new WeakMap();
  const hex = (bytes) =>
    Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('');

  async function keyId(token) {
    if (typeof token !== 'string' || !/^[a-f0-9]{64}$/.test(token)) {
      throw new Error('Invalid local session.');
    }
    if (!window.isSecureContext || !window.crypto?.subtle) {
      throw new Error('Open FirstSpend on localhost in a current browser to use a Testnet wallet.');
    }
    const data = new TextEncoder().encode('firstspend:buyer:v2|' + token);
    return hex(await crypto.subtle.digest('SHA-256', data));
  }

  // Resolve only after a committed transaction. Some browsers expose
  // IndexedDB but refuse to store CryptoKey records in private browsing.
  function access(action, id, row) {
    return new Promise((resolve, reject) => {
      const open = indexedDB.open('FirstSpend.Testnet.v2', 1);
      open.onupgradeneeded = () => {
        const store = open.result.createObjectStore(storeName);
        store.createIndex('expires', 'expires');
      };
      open.onerror = () => reject(open.error);
      open.onsuccess = () => {
        const db = open.result;
        try {
          const tx = db.transaction(storeName, 'readwrite');
          tx.onabort = () => reject(tx.error);
          const store = tx.objectStore(storeName);
          const expired = store.index('expires').openKeyCursor(IDBKeyRange.upperBound(Date.now()));
          expired.onsuccess = () => {
            const cursor = expired.result;
            if (cursor) {
              store.delete(cursor.primaryKey);
              cursor.continue();
            }
          };
          const request = action === 'add' ? store.add(row, id) : store[action](id);
          tx.oncomplete = () => resolve(request.result);
        } catch (e) {
          reject(e);
        } finally {
          db.close();
        }
      };
    });
  }

  function wallet(id, row, persistent) {
    if (!row || !Number.isSafeInteger(row.expires) || row.expires <= Date.now()) return null;
    if (
      row.privateKey?.extractable !== false ||
      row.privateKey.type !== 'private' ||
      row.privateKey.algorithm.name !== 'Ed25519' ||
      !row.privateKey.usages.includes('sign') ||
      !/^[0-9a-f]{64}$/.test(row.publicKey)
    ) {
      throw new Error(
        'The stored Testnet key is unavailable. Check the last payment before starting over.'
      );
    }
    // Retain the local lookup reference separately so the key handle never
    // contains the server token and becomes unusable here after "Forget".
    handles.set(row.privateKey, id);
    return Object.freeze({ ...row, persistent });
  }

  async function create(token) {
    const id = await keyId(token);
    const pair = await crypto.subtle.generateKey({ name: 'Ed25519' }, false, ['sign', 'verify']);
    const publicKey = hex(await crypto.subtle.exportKey('raw', pair.publicKey));
    const row = { publicKey, privateKey: pair.privateKey, expires: Date.now() + lifetime };
    if (volatile.has(id)) throw new Error('This wallet already exists.');
    try {
      await access('add', id, row);
      return wallet(id, row, true);
    } catch (e) {
      if (e?.name === 'ConstraintError') throw new Error('This wallet already exists.');
      volatile.set(id, row);
      return wallet(id, row, false);
    }
  }

  async function load(token) {
    const id = await keyId(token);
    return find(id);
  }

  async function find(id) {
    if (volatile.has(id)) {
      const saved = wallet(id, volatile.get(id), false);
      if (!saved) volatile.delete(id);
      return saved;
    }
    try {
      return wallet(id, await access('get', id), true);
    } catch {
      // Never regenerate a key silently. Existing receipts remain readable.
      return null;
    }
  }

  async function forget(token) {
    const id = await keyId(token);
    if (volatile.delete(id)) return;
    await access('delete', id);
  }

  // The checkout calls verifyPayment immediately before signing the exact hash.
  async function sign(buyer, hash) {
    if (typeof hash !== 'string' || !/^[0-9a-f]{64}$/.test(hash)) {
      throw new Error('Invalid transaction hash.');
    }
    const id = handles.get(buyer?.privateKey);
    const active = id && (await find(id));
    if (!active || active.publicKey !== buyer.publicKey || active.expires !== buyer.expires) {
      throw new Error('The Testnet wallet is unavailable. Check the original invoice.');
    }
    const bytes = Uint8Array.from(hash.match(/../g), (pair) => parseInt(pair, 16));
    return hex(await crypto.subtle.sign({ name: 'Ed25519' }, active.privateKey, bytes));
  }

  window.FSWallet = Object.freeze({ create, load, forget, sign });
})();
