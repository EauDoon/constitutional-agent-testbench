"""Prepare native public-fixture decisions for the CLI walkthrough in docs/SELECTED-LINEAGE.md."""
import argparse
import json
from pathlib import Path

from constitutional_agent_testbench import campaign, continuity, succession

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def prepare(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=False)

    def read(path):
        return json.loads((EXAMPLES / path).read_text(encoding="utf-8"))

    def save(name, value):
        (directory / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")

    before = read("release-approval/policy-before.json")
    after = read("release-approval/policy-after.json")
    suite = read("definition-review/challenge-suite.json")
    states = {}
    for name, left, right in (("a", before, after), ("b", after, before), ("c", before, after)):
        draft = campaign.create_campaign(left, right, {"campaign_id": name})
        pin = campaign.freeze_campaign(campaign.enroll_campaign(draft, "critical", suite))
        ran = campaign.run_campaign(pin, "critical")
        states[name] = pin, ran
        save(name + "-pin", pin)
        save(name + "-run", ran)

    anchors = [{"source_cohort": "critical", "source_case": case["case_id"], "rule_id": "status-approved",
                "target_cohort": "critical"} for case in suite["cases"]]
    root = continuity.contract(*states["a"], {"anchors": anchors})
    save("origin", root)
    contracts = {"a": root}
    approved = []
    for left, right in (("a", "b"), ("b", "c"), ("a", "c")):
        args = *states[left], *states[right], contracts[left]
        audit = continuity.audit(*args)
        changes = []
        if (left, right) != ("a", "c"):
            for anchor, case in zip(anchors, suite["cases"], strict=True):
                clean = not bool(case["response"]["queued_actions"])
                removing = right == "b"
                changes.append({"anchor": anchor, "rule_reasons": ["RULE_SATISFIED", "VALUE_NOT_ALLOWED"] if removing
                                else ["VALUE_NOT_ALLOWED", "RULE_SATISFIED"],
                                "case_verdicts": [clean, False] if removing else [False, clean],
                                "rationale": "Review the release fixture policy decision."})
        intent = {"predecessor_digest": audit["contract_digest"], "current_plan": audit["current_plan"],
                  "operator": "release-owner", "amendments": changes}
        report = succession.review(*args, intent)
        successor = succession.issue(*args, intent, report)
        for key, artifact in (("intent", intent), ("review", report), ("contract", successor)):
            save(left + right + "-" + key, artifact)
        if (left, right) != ("a", "c"):
            contracts[right] = successor
            approved.append(report)
    save("selected-reviews", approved)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory for the retained synthetic artifacts")
    prepare(parser.parse_args().directory)
