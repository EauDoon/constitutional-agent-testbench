"""Refresh the examples inside the offline browser playground from the public fixtures.

The packaged page is the source. ``docs/playground.html`` is a byte copy of it, so
the page also opens from a checkout and from GitHub Pages.
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "src" / "constitutional_agent_testbench" / "playground_page.html"
COPY = ROOT / "docs" / "playground.html"
EXAMPLES = ROOT / "examples"
START = "<!-- BEGIN examples -->"
END = "<!-- END examples -->"


def _text(name):
    return (EXAMPLES / name).read_text("utf-8")


def _pretty(value):
    return json.dumps(value, indent=2, ensure_ascii=False)


def _suite(*cases):
    """Build a small suite from single-response fixtures: ``(case ID, file, expected)``."""

    return _pretty({"suite_version": "1.0", "cases": [
        {"case_id": name, "response": json.loads(_text(path)), "expected_passed": expected}
        for name, path, expected in cases]})


def examples():
    release = _text("release-approval/suite-before.json")
    shown = "conditional-status-with-queue"
    response = next(case["response"] for case in json.loads(release)["cases"] if case["case_id"] == shown)
    return [
        {"title": "Release approval", "policy": _text("release-approval/policy-before.json"),
         "response": _pretty(response), "suite": release, "current": shown},
        {"title": "Agent action gate", "policy": _text("conditional-policy.json"),
         "response": _pretty(json.loads(_text("conditional-failing-response.json"))), "current": "unknown-recipient",
         "suite": _suite(("refund-within-limits", "conditional-passing-response.json", True),
                         ("unknown-recipient", "conditional-failing-response.json", False))},
        {"title": "Refund proposal", "policy": _pretty(json.loads(_text("rail/refund-policy.json"))),
         "response": _text("rail/refund-proposal-over-limit.json"), "current": "over-limit",
         "suite": _suite(("within-limit", "rail/refund-proposal.json", True),
                         ("over-limit", "rail/refund-proposal-over-limit.json", False))},
        {"title": "Typed summary", "policy": _text("typed-policy.json"),
         "response": _text("typed-failing-response.json"), "current": "typed-failing",
         "suite": _suite(("typed-passing", "typed-passing-response.json", True),
                         ("typed-failing", "typed-failing-response.json", False))},
    ]


def refreshed(page):
    before, rest = page.split(START)
    _, after = rest.split(END)
    payload = json.dumps(examples(), ensure_ascii=True, indent=0).replace("<", r"\u003c")
    return f'{before}{START}\n<script id="examples" type="application/json">{payload}</script>\n{END}{after}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if either checked-in page is stale")
    args = parser.parse_args()
    current = PAGE.read_text("utf-8")
    page = refreshed(current)
    if args.check:
        if page != current or not COPY.is_file() or COPY.read_text("utf-8") != page:
            parser.exit(1, "The playground page is stale. Run scripts/refresh_playground.py\n")
        return
    for path in (PAGE, COPY):
        path.write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
