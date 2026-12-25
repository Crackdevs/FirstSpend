"""Package the optional, local-only usability study with the public replay."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
import export


def build():
    html = export.page()
    # Use the same offline UI and receipt data, with only the study's navigation.
    prefix, marker, tail = html.partition("async function route() {")
    if not marker or "route();" not in tail or "const offline = true;" not in prefix:
        raise ValueError("Check the replay entry point before rebuilding this study.")
    js = (HERE / "study.js").read_text(encoding="utf8")
    html = prefix + js + "\n</script>" + tail.split("</script>", 1)[1]
    html = html.replace('href="#checkout" aria-label="FirstSpend recorded checkout"', '')
    html = html.replace('aria-label="Workspace"', 'aria-label="Study"')
    html = html.replace('<body>', '<body data-study>')
    html = html.replace("Pay from a pending payout", "Checkout study")
    css = (HERE / "study.css").read_text(encoding="utf8")
    policy = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
              "img-src data:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'")
    html = html.replace("</head>", f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
                        f'<meta name="referrer" content="no-referrer"><style>{css}</style></head>')
    return html


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) == 2 else ROOT.parent / "FirstSpend-Study.html"
    target.write_text(build(), encoding="utf8", newline="\n")
    print(target)
