const RECORD = {
  "network": "stellar:testnet",
  "sdk": "15.0.0",
  "accounts": {
    "sponsor": "GAPXO3YC66RCHCCSNO6DUCR2BPKMFI3RXMAX3PUBLEXQCDBGCR7P6CBM",
    "issuer": "GACANQJSO6WOCKSB3ODACQ2XOIHCXFXFYM4ECRZENS6AXR4B3ZLLQ73C",
    "buyer": "GADFDCKI35BYZMXNF6GNR2B5PUTBMMZ6KUQMJHWA4B6S6DDFEKF2QDH6",
    "shop": "GA5DWWMQUISDRPLHD5WVZW72YJWU76AVWPNBX7UTWYFHSEN6T7BX43HN",
    "maker": "GDT27JO273VELAUVS3QA4X5N3V73FVRON6UWMCLD6U7S2TDIHOSN6QAV"
  },
  "token": "DEMO:GACANQJSO6WOCKSB3ODACQ2XOIHCXFXFYM4ECRZENS6AXR4B3ZLLQ73C",
  "transactions": [
    {
      "hash": "5ef4f59d67ca126ac4359f15c581a0600b9e663317992c6537a0a8a49ba0a6be",
      "ledger": 6424779,
      "created_at": "2026-12-24T21:25:54Z",
      "successful": true,
      "operation_count": 8,
      "fee_charged": "800",
      "step": "setup",
      "codes": {}
    },
    {
      "hash": "39ced05f6e18775782ce7c3efa41124083008e636bedb805f6ce061d6cc7a336",
      "ledger": 6424780,
      "created_at": "2026-12-24T21:25:59Z",
      "successful": false,
      "operation_count": 6,
      "fee_charged": "600",
      "step": "merchant_missing_line",
      "codes": {
        "transaction": "tx_failed",
        "operations": [
          "op_success",
          "op_success",
          "op_success",
          "op_success",
          "op_no_trust",
          "op_invalid_limit"
        ]
      },
      "claim_still_available": true
    },
    {
      "hash": "017d7cc656fb1db8799e41f1b6d2575badb900060cb59a2eef4387043a71fbc5",
      "ledger": 6424781,
      "created_at": "2026-12-24T21:26:04Z",
      "successful": true,
      "operation_count": 1,
      "fee_charged": "100",
      "step": "shop_ready",
      "codes": {}
    },
    {
      "hash": "cda3e77b3e7acf695556f6c97f7d5a70d3157735b483aaf04c9588159d78cb96",
      "ledger": 6424782,
      "created_at": "2026-12-24T21:26:09Z",
      "successful": true,
      "operation_count": 6,
      "fee_charged": "600",
      "step": "pay_exact",
      "codes": {},
      "claim_still_available": false
    },
    {
      "hash": "75c74913a6cbf7997d1f7a2873a7998c87630c29f81dc112f5f300edbe181e4e",
      "ledger": 6424783,
      "created_at": "2026-12-24T21:26:14Z",
      "successful": false,
      "operation_count": 7,
      "fee_charged": "700",
      "step": "price_over_cap",
      "codes": {
        "transaction": "tx_failed",
        "operations": [
          "op_success",
          "op_success",
          "op_success",
          "op_success",
          "op_success",
          "op_over_source_max",
          "op_low_reserve"
        ]
      },
      "claim_still_available": true
    },
    {
      "hash": "a8389e2fdc1438eecc2e80038b414b9d4c34418b75df7eda6055694853dcf9a9",
      "ledger": 6424784,
      "created_at": "2026-12-24T21:26:19Z",
      "successful": true,
      "operation_count": 7,
      "fee_charged": "700",
      "step": "pay_keep_change",
      "codes": {},
      "claim_still_available": false
    }
  ],
  "checkpoints": [
    {
      "checkpoint": "before",
      "buyer_XLM": "1.0000000",
      "buyer_DEMO": null,
      "shop_DEMO": null,
      "buyer_sponsored": 0,
      "sponsor_sponsoring": 0
    },
    {
      "checkpoint": "after_rejection",
      "buyer_XLM": "1.0000000",
      "buyer_DEMO": null,
      "shop_DEMO": null,
      "buyer_sponsored": 0,
      "sponsor_sponsoring": 0
    },
    {
      "checkpoint": "after_exact",
      "buyer_XLM": "1.0000000",
      "buyer_DEMO": null,
      "shop_DEMO": "40.0000000",
      "buyer_sponsored": 0,
      "sponsor_sponsoring": 0
    },
    {
      "checkpoint": "after_price_rejection",
      "buyer_XLM": "1.0000000",
      "buyer_DEMO": null,
      "shop_DEMO": "40.0000000",
      "buyer_sponsored": 0,
      "sponsor_sponsoring": 0
    },
    {
      "checkpoint": "after_change",
      "buyer_XLM": "1.6000000",
      "buyer_DEMO": "14.8800000",
      "shop_DEMO": "75.0000000",
      "buyer_sponsored": 0,
      "sponsor_sponsoring": 0
    }
  ],
  "claims": {
    "40": "0000000073c5f3a6c3a2066a9f3a5d2f7f886959489d9497c4c644ca08d00edeae172ec2",
    "50": "0000000099cf326924d8814a29e583326818f63d30e66ca75882534ea6bd2fc3e52b11c7"
  },
  "origin": "5ef4f59d67ca126ac4359f15c581a0600b9e663317992c6537a0a8a49ba0a6be",
  "passed": true
}
;
