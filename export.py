"""Build the recorded checkout using only public data from the verified payment run."""
import base64
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
FONTS = ("HankenGrotesk", "GeistMono")


def embed(path, mime):
    encoded = base64.b64encode((WEB / path).read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def public_replay():
    proof = json.loads((ROOT / "docs/proof-v2.json").read_text(encoding="utf-8"))
    order = proof["paid"]["order"]

    def receipt(attempt):
        terms = {key: attempt["info"][key] for key in ("total", "buyer", "claim", "funded")}
        return dict(attempt["receipt"], **terms, invoice=order["amount"],
                    orderId=order["id"], cap=attempt["cap"])

    failed, paid = map(receipt, proof["paid"]["attempts"])
    if failed["success"] or not paid["success"] or failed["claim"] != paid["claim"]:
        raise ValueError("The demo requires a rollback and a successful retry of the same payout.")
    other = proof["untouched"]["order"]
    if (proof["untouched"]["attempts"] or other["id"] == order["id"]
            or any(order[k] != other[k] for k in ("amount", "shop", "issuer"))):
        raise ValueError("The comparison needs an untouched second invoice for the same shop and price.")
    replay = dict(story=order, other=other["id"], failed=failed, paid=paid)
    if proof.get("small"):
        replay["small"] = proof["small"]["attempts"][-1]["receipt"]
        replay["smallOrigin"] = proof["small"].get("claimOrigin")
    exercise = json.loads((ROOT / "docs/wallet-proof.json").read_text(encoding="utf8"))
    first, again = exercise["payments"]
    recovered = exercise["recovery"]
    if (exercise["network"] != "stellar:testnet" or not first["receipt"]["success"]
            or not again["receipt"]["success"] or recovered["recovery"] != "reclaimed"
            or first["info"]["buyer"] != again["info"]["buyer"] or not again["info"]["hasLine"]):
        raise ValueError("The wallet replay needs two payments and a sender recovery.")
    replay["wallet"] = dict(opening=exercise["opening"], first=first["receipt"],
                            again=again["receipt"], payout=first["source"]["hash"],
                            returned=dict(hash=recovered["reclaimHash"], success=True,
                                          ledger=recovered["reclaimLedger"]))
    return "const DEMO = " + json.dumps(replay, indent=2) + ";\n"


def page():
    html = (WEB / "index.html").read_text(encoding="utf8")
    css = (WEB / "style.css").read_text(encoding="utf8")
    licenses = []
    for font in FONTS:
        path = f"vendor/{font}.woff2"
        css = css.replace(path, embed(path, "font/woff2"))
        license_text = (WEB / f"vendor/LICENSE-{font}.txt").read_text(encoding="utf8")
        licenses.append(f"<!-- {font} font license\n{license_text}\n-->\n")
    html = html.replace('="mark.svg"', '="' + embed("mark.svg", "image/svg+xml") + '"')
    html = html.replace('<link rel="stylesheet" href="style.css">', "<style>" + css + "</style>")
    for path in ("vendor/stellar-sdk.min.js", "vendor/varial-sdk.min.js", "connected.js",
                 "verify.js", "wallet.js"):
        html = html.replace(f'<script src="{path}"></script>', "")
    for path in ("record.js", "demo.js", "app.js"):
        code = (WEB / path).read_text(encoding="utf-8-sig")
        if path == "app.js":
            code = code.replace("const offline = location.protocol === 'file:';", "const offline = true;")
            # The checkout and merchant screens share one artwork constant.
            if code.count("cedar.svg") != 1:
                raise ValueError("Use a single marketArt declaration for the Cedar Market artwork.")
            code = code.replace("cedar.svg", embed("cedar.svg", "image/svg+xml"))
            assert "const offline = true;" in code
        if path == "demo.js":
            assert code == public_replay(), "Run python export.py to refresh the Testnet recording."
        assert "</script>" not in code.lower()
        html = html.replace(f'<script src="{path}"></script>', "<script>" + code + "</script>")
    assert "<script src=" not in html and ".woff2" not in html
    return html.replace("</html>", "".join(licenses) + "</html>")


if __name__ == "__main__":
    (WEB / "demo.js").write_text(public_replay(), encoding="utf8", newline="\n")
    target = Path(sys.argv[1]) if len(sys.argv) == 2 else ROOT / "FirstSpend.html"
    target.write_text(page(), encoding="utf8", newline="\n")
    print("Replay written to", target)
