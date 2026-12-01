"""Joint decisions over retained release-approval policies and cases."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from constitutional_agent_testbench import campaign, continuity, joint, lineage, qualification
from constitutional_agent_testbench.workflow import WorkflowInputError

ROOT = Path(__file__).resolve().parents[1] / "examples"


def asset(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def delivery_pair(name, left, right, cases, target=None):
    suite = {"suite_version": "1.1", "cases": cases}
    state = campaign.create_campaign(left, right, {"campaign_id": name})
    pin = campaign.freeze_campaign(campaign.enroll_campaign(state, name, suite))
    state = campaign.run_campaign(pin, name)
    anchors = [
        {
            "source_cohort": name,
            "source_case": c["case_id"],
            "target_cohort": target or name,
            "rule_id": "status-approved",
        }
        for c in cases
    ]
    contract = continuity.contract(pin, state, {"anchors": anchors})
    archive = lineage.start(pin, state, contract)
    selection = lineage.select(pin, state, contract, [], pin, state, contract)
    return qualification.pin(archive, selection), qualification.build(archive, selection)


def scope(**members):
    return (
        {"roster_version": "1.0", "pins": {name: pair[0] for name, pair in members.items()}},
        {"delivery_version": "1.0", "packs": {name: pair[1] for name, pair in members.items()}},
    )


class JointTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = asset("release-approval/policy-before.json")
        cls.after = asset("release-approval/policy-after.json")
        cls.cases = asset("definition-review/challenge-suite.json")["cases"]
        cls.a = delivery_pair("a", cls.before, cls.after, cls.cases)
        # Renaming cases and reversing their order must not change response identity.
        renamed = [{**c, "case_id": "other-" + c["case_id"]} for c in reversed(cls.cases)]
        cls.b = delivery_pair("b", cls.after, cls.before, renamed, "a")
        cls.c = delivery_pair("c", cls.before, cls.after, cls.cases)

    def test_direct_conflicts_against_independent_fixture_oracle(self):
        roster, delivery = scope(a=self.a, b=self.b, c=self.c)
        review = joint.reconcile(roster, delivery)
        clean, queued = [digest(c["response"]) for c in self.cases]
        expected = {("verdict", clean), ("rule_reason", clean), ("rule_reason", queued)}
        self.assertCountEqual(
            expected, [(item["kind"], item["response_digest"]) for item in review["conflicts"]]
        )
        self.assertFalse(review["directly_consistent"])
        self.assertEqual((review["routed_cases"], review["unique_responses"]), (6, 2))
        self.assertEqual(review["roster_digest"], digest(roster))
        for item in review["conflicts"]:
            names = {
                str(alt["requires"]): [r["consumer"] for r in alt["routes"]] for alt in item["alternatives"]
            }
            self.assertEqual(sorted(names.values()), [["a", "c"], ["b"]])
        report = joint.qualify(roster, delivery, self.after)
        self.assertEqual(report["decision"], "conflicting_obligations")
        self.assertEqual(
            {name: row["matching_cases"] for name, row in report["consumers"].items()},
            {"a": 2, "b": 0, "c": 2},
        )
        self.assertNotIn("Synthetic release approval example.", json.dumps(report))
        self.assertTrue(joint.verify(roster, delivery, self.after, report)["verified"])

    def test_same_case_names_with_different_responses_do_not_collide(self):
        joined = scope(
            clean=delivery_pair("clean", self.before, self.after, [self.cases[0]]),
            queued=delivery_pair(
                "queued", self.after, self.before, [dict(self.cases[1], case_id=self.cases[0]["case_id"])]
            ),
        )
        result = joint.reconcile(*joined)
        self.assertTrue(result["directly_consistent"])
        self.assertEqual(result["unique_responses"], 2)
        self.assertEqual(joint.qualify(*joined, self.after)["decision"], "candidate_mismatch")

    def test_one_evaluation_per_unique_response_and_same_native_diagnostics(self):
        roster, delivery = scope(a=self.a, c=self.c)
        with patch.object(joint, "_evaluate_compiled", wraps=joint._evaluate_compiled) as evaluate:
            report = joint.qualify(roster, delivery, self.before)
        self.assertEqual(evaluate.call_count, 2)
        self.assertEqual(report["decision"], "candidate_mismatch")
        for name in ("a", "c"):
            native = qualification.check(delivery["packs"][name], roster["pins"][name], self.before)
            mismatches = report["consumers"][name]["mismatches"]
            self.assertEqual(
                [{k: v for k, v in row.items() if k != "response_digest"} for row in mismatches],
                native["cases"],
            )
        self.assertTrue(joint.qualify(roster, delivery, self.after)["qualifies"])
        widened = asset("definition-review/revision-policy.json")
        report = joint.qualify(roster, delivery, widened)
        self.assertTrue(report["qualifies"])
        self.assertFalse(joint.verify(roster, delivery, self.after, report)["verified"])

    def test_distinct_responses_prove_global_presence_incompatibility(self):
        absent = deepcopy(self.before)
        absent["rules"] = [r for r in absent["rules"] if r["rule_id"] != "status-approved"]
        retired = delivery_pair("retired", self.before, absent, [self.cases[0]])
        stated = delivery_pair("stated", self.before, self.after, [self.cases[1]])
        joined = scope(retired=retired, stated=stated)
        conflicts = joint.reconcile(*joined)["conflicts"]
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["kind"], "rule_presence")
        self.assertEqual(conflicts[0]["rule_id"], "status-approved")
        self.assertEqual(
            {a["requires"]: a["routes"][0]["consumer"] for a in conflicts[0]["alternatives"]},
            {False: "retired", True: "stated"},
        )
        self.assertFalse(joint.qualify(*joined, absent)["qualifies"])
        self.assertFalse(joint.qualify(*joined, self.after)["qualifies"])

    def test_changed_nonselected_peer_can_explain_candidate_only_mismatch(self):
        joined = scope(a=self.a, c=self.c)
        no_queue = deepcopy(self.after)
        no_queue["rules"] = [r for r in no_queue["rules"] if r["rule_id"] != "queue-empty"]
        report = joint.qualify(*joined, no_queue)
        self.assertEqual(report["decision"], "candidate_mismatch")
        case = report["consumers"]["a"]["mismatches"][0]
        self.assertEqual(case["outcome"], "unexpected_pass")
        self.assertFalse(case["selected_reason_changes"])
        self.assertEqual(
            case["failure_changes"],
            [dict(rule_id="queue-empty", expected="VALUE_NOT_EMPTY_LIST", actual=None, selected=False)],
        )

    def test_roster_binds_all_members_and_recovery_is_exact(self):
        roster, delivery = scope(a=self.a, b=self.b, c=self.c)
        ref = joint.qualify(roster, delivery, self.after)
        _, short = scope(a=self.a, c=self.c)
        with self.assertRaises(WorkflowInputError):
            joint.reconcile(roster, short)
        with self.assertRaises(WorkflowInputError):
            joint.reconcile(scope(a=self.a)[0], delivery)
        swapped = deepcopy(delivery)
        swapped["packs"]["a"] = swapped["packs"]["c"]
        with self.assertRaises(WorkflowInputError):
            joint.qualify(roster, swapped, self.after)
        for edit in ("conflicts", "consumer", "verdict"):
            altered = deepcopy(ref)
            if edit == "conflicts":
                altered["review"]["conflicts"] = []
            if edit == "consumer":
                del altered["consumers"]["b"]
            if edit == "verdict":
                altered["qualifies"] = True
            self.assertFalse(joint.verify(roster, delivery, self.after, altered)["verified"])
        self.assertEqual(joint.qualify(*scope(c=self.c, b=self.b, a=self.a), self.after), ref)

    def test_bounds_and_broken_envelopes(self):
        roster, delivery = scope(a=self.a)
        for r, d in (
            ({"roster_version": "2.0", "pins": roster["pins"]}, delivery),
            ({}, delivery),
            scope(),
            scope(**{str(i): self.a for i in range(17)}),
            scope(**{"bad alias": self.a}),
        ):
            with self.assertRaises(WorkflowInputError):
                joint.reconcile(r, d)
        with patch.object(campaign, "MAX_RULE_CASES", 1), self.assertRaises(WorkflowInputError):
            joint.qualify(roster, delivery, self.after)

    def test_real_cli_assembly_gates_and_recovery(self):
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory)

            def put(name, obj):
                path = d / name
                path.write_text(json.dumps(obj), encoding="utf-8")
                return path

            def cli(code, *args):
                run = subprocess.run(
                    [sys.executable, "-m", "constitutional_agent_testbench", *map(str, args)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(run.returncode, code, run.stderr)
                return json.loads(run.stderr if code == 2 else run.stdout)

            for name, pair in (("a", self.a), ("b", self.b), ("c", self.c)):
                put(name + ".pin", pair[0])
                put(name + ".pack", pair[1])
            policy = put("proposal", self.after)
            names = ("a", "b", "c")

            def create(command, names, extension, target):
                args = [v for n in names for v in ("--member", n, d / (n + extension))]
                cli(0, command, *args, "--output", target)

            roster, delivery, report = d / "roster", d / "delivery", d / "report"
            create("joint-roster", names, ".pin", roster)
            create("joint-delivery", names, ".pack", delivery)
            cli(1, "joint-obligations", roster, delivery, "--strict-exit")
            cli(1, "joint-qualify", roster, delivery, policy, "--strict-exit", "--output", report)
            self.assertTrue(
                cli(0, "joint-verify", roster, delivery, policy, report, "--strict-exit")["verified"]
            )
            original = report.read_bytes()
            create("joint-delivery", ("a", "c"), ".pack", delivery)
            cli(2, "joint-qualify", roster, delivery, policy, "--output", d / "invalid")
            self.assertFalse((d / "invalid").exists())
            create("joint-delivery", reversed(names), ".pack", delivery)
            cli(1, "joint-qualify", roster, delivery, policy, "--strict-exit", "--output", report)
            self.assertEqual(report.read_bytes(), original)
            cli(2, "joint-roster", "--member", "a", d / "a.pin", "--output", d / "a.pin")
            cli(2, "joint-roster", "--member", "a", d / "a.pin", "--member", "a", d / "c.pin")
            cli(2, "joint-roster", "--member", "a", "-", "--member", "c", "-")
            cli(2, "joint-roster", "--member", "a", d / "a.pack")
            cli(2, "joint-delivery", "--member", "a", d / "a.pin")
            create("joint-roster", ("a", "c"), ".pin", roster)
            create("joint-delivery", ("a", "c"), ".pack", delivery)
            self.assertEqual(
                cli(0, "joint-qualify", roster, delivery, policy, "--strict-exit")["decision"], "qualified"
            )
