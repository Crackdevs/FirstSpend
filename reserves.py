"""Conservative Stellar Testnet reserve and direct conversion limits."""
from decimal import Decimal as D


def snapshot(account, issuer, reserve_stroops):
    """Read the buyer's actual reserve obligations and spendable native balance."""
    base = D(str(reserve_stroops)) / 10_000_000
    if not D(0) < base <= D("0.5"):
        raise ValueError("The current Testnet base reserve is outside this demo's limits.")
    entries, sponsored, sponsoring = (
        account[k] for k in ("subentry_count", "num_sponsored", "num_sponsoring"))
    if not all(type(n) is int and n >= 0 for n in (entries, sponsored, sponsoring)):
        raise ValueError("Cannot determine this wallet's reserve.")
    units = 2 + entries + sponsoring - sponsored
    native, = (b for b in account["balances"] if b["asset_type"] == "native")
    opening, selling = D(native["balance"]), D(native["selling_liabilities"])
    free = opening - selling - base * units
    if units < 0 or min(free, selling) < 0:
        raise ValueError("This account cannot cover its existing reserve and liabilities.")
    line = next((b for b in account["balances"] if b.get("asset_code") == "DEMO"
                 and b.get("asset_issuer") == issuer), None)
    if line is not None and not line.get("is_authorized"):
        raise ValueError("The wallet cannot receive this DEMO asset.")
    if line is None and entries >= 1000:
        raise ValueError("This wallet cannot open another trustline.")
    return dict(openingXlm=f"{opening:.7f}", minimumXlm=f"{base * units:.7f}",
                sellingXlm=f"{selling:.7f}", availableXlm=f"{free:.7f}", baseXlm=f"{base:.7f}",
                hasLine=line is not None, funded=line is not None or free >= base)


def ceiling(remaining):
    """A cap can never use money owed to the merchant."""
    return f"{min(remaining, D('0.15')):.2f}"


def target(info, order):
    """Keep the original demo's 0.10 XLM buffer only on its larger payouts."""
    remaining = D(info["total"]) - D(order["amount"])
    if info["funded"] or remaining == 0:
        return D(0)
    if info.get("existing"):
        gap = D(info["baseXlm"]) - D(info["availableXlm"])
        if not D(0) < gap <= D("0.5"):
            raise ValueError("Wallet reserve changed. Check the account again.")
        return gap
    return D("0.5") if remaining <= D("0.15") else D("0.6")
