// Isolated browser test only. Use a synthetic account, never an installed extension.
(() => {
  const { Keypair, Networks, TransactionBuilder } = window.StellarSdk;
  const buyer = Keypair.random();
  const address = buyer.publicKey();
  window.freighterApi = {
    isConnected: async () => ({isConnected: true}),
    getAddress: async () => ({address}),
    requestAccess: async () => ({address}),
    getNetwork: async () => ({networkPassphrase: Networks.TESTNET}),
    signTransaction: async (xdr, opts) => {
      if (opts.networkPassphrase !== Networks.TESTNET || opts.address !== address)
        throw Error('Wrong fixture account');
      const tx = TransactionBuilder.fromXdr(xdr, Networks.TESTNET);
      tx.sign(buyer);
      return {signedTxXdr: tx.toXdr(), signerAddress: address};
    },
  };
})();
