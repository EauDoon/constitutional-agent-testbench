"""Exercise full authoring/replay workflows through the public CLI boundary."""
import io
import json
import os
import stat
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from constitutional_agent_testbench.cli import main
from constitutional_agent_testbench.common import write_json, JsonOutputError


class CorpusCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = self.save("policy.json", {"schema_version": "1.0", "policy_id": "demo",
            "rules": [{"rule_id": "r", "kind": "false", "path": "action"}]})
        self.suite = self.save("suite.json", {"suite_version": "1.1", "cases": [
            {"case_id": "pass", "response": {"action": False}, "expected_passed": True},
            {"case_id": "fail", "response": {}, "expected_passed": False,
             "expected_rules": {"r": {"passed": False, "reason_code": "FIELD_MISSING"}}}]})

    def save(self, name, data):
        path = self.root / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def call(self, *arguments, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", io.StringIO(stdin)):
            code = main(list(arguments))
        return code, json.loads(out.getvalue() or err.getvalue())

    def test_shard_groups_canonical_responses_before_balancing_in_source_order(self):
        rows = [{"case_id": key, "response": {"n": n, "ok": True}, "expected_passed": key != "d"}
                for key, n in zip("abcdef", (1, 2, 3, 1, 2, 1))]
        rows[3]["response"] = {"ok": True, "n": 1}
        path = self.save("source", {"suite_version": "1.1", "cases": rows})
        for index, expected in enumerate(("adf", "bce")):
            args = ("shard-suite", path, "-", "--group-responses")
            code, result = self.call(*args, stdin=json.dumps({"index": index, "count": 2}))
            self.assertEqual(code, 0)
            self.assertEqual(result["cases"], [row for row in rows if row["case_id"] in expected])
        self.assertEqual(self.call(*args, stdin='{"index": 0, "count": 4}')[0], 2)

    def test_restore_order_preserves_reviews_and_requires_complete_unchanged_inputs(self):
        source = json.loads(Path(self.suite).read_text())
        first, last = source["cases"]
        updated = dict(first, expected_passed=False)
        right = self.save("right", dict(source, cases=[updated]))
        left = self.save("left", dict(source, cases=[last]))
        command = ("merge-suites", left, right, "--restore-order")
        self.assertEqual(self.call(*command, self.suite), (0, dict(source, cases=[updated, last])))
        for wrong in (None, dict(source, cases=[first]), dict(source, cases=[first, dict(last, case_id="x")]),
                      dict(source, cases=[dict(first, response={"action": 0}), last])):
            self.assertEqual(self.call(*command, "-", stdin=json.dumps(wrong))[0], 2)
        for extra in (("--restore-order", self.suite), ("--output", self.suite), ("--apply-expectations",)):
            self.assertEqual(self.call(*command, self.suite, *extra)[0], 2)
        self.assertEqual(json.loads(Path(self.suite).read_text()), source)

    def test_capture_only_selected_rules_preserves_other_assertions_and_checks_whole_suite(self):
        policy = self.save("checks", {"schema_version": "1.0", "policy_id": "demo", "rules": [
            {"rule_id": key, "kind": "false", "path": key} for key in ("action", "r", "extra")]})
        missing = {"passed": False, "reason_code": "FIELD_MISSING"}
        case = {"case_id": "missing", "response": {}, "expected_passed": False, "expected_rules": {"r": missing}}
        suite = {"suite_version": "1.1", "cases": [case]}
        args = ("capture-assertions", policy, "-", "--rule", "action")
        code, result = self.call(*args, stdin=json.dumps(suite))
        self.assertEqual(code, 0)
        self.assertEqual(result["cases"][0]["expected_rules"], {"action": missing, "r": missing})
        for rule in ("action", "unknown"):
            self.assertEqual(self.call(*args, "--rule", rule, stdin=json.dumps(suite))[0], 2)
        case["expected_rules"]["r"] = {"passed": True, "reason_code": "RULE_SATISFIED"}
        self.assertEqual(self.call(*args, stdin=json.dumps(suite))[0], 2)

    def test_rule_outcomes_distinguish_observations_from_partial_assertions(self):
        original = json.loads(Path(self.suite).read_text())
        clean, missing = original["cases"]
        wrong = dict(missing, case_id="wrong", expected_rules={"r": {"passed": False, "reason_code": "VALUE_NOT_FALSE"}})
        path = self.save("suite2", dict(original, cases=[clean, wrong, missing]))
        cmd = ("select-outcomes", self.policy, path, "-", "--rule", "r")
        for mode, rows in (("matched", [missing]), ("mismatched", [wrong]), ("failed", [wrong, missing]),
                           ("passed", [clean])):
            self.assertEqual(self.call(*cmd, stdin=json.dumps(mode)), (0, dict(original, cases=rows)))
        self.assertEqual(self.call(*cmd, "--rule", "r", stdin='"failed"')[0], 2)

    def test_export_and_replay_workflow_and_strict_regression(self):
        bundle = str(self.root / "bundle.json")
        self.assertEqual(self.call("create-replay", self.policy, self.suite, "--output", bundle),
                         (0, {"output_written": True}))
        self.assertEqual(self.call("replay", bundle, "--strict-exit")[0], 0)
        data = json.loads(Path(bundle).read_text())
        data["receipt"]["evaluation"]["matches_expectations"] = False
        Path(bundle).write_text(json.dumps(data))
        self.assertEqual(self.call("replay", bundle, "--strict-exit")[0], 1)
        self.assertEqual(self.call("replay", "-", "--strict-exit", stdin=json.dumps(data))[0], 1)

    def test_restore_removed_original_cases_without_reverting_edits(self):
        old = json.loads(Path(self.suite).read_text(encoding="utf-8"))
        old["cases"].append({"case_id": "extra", "response": {"action": False}, "expected_passed": True})
        before = self.save("before.json", old)
        after = self.save("after.json", {"suite_version": "1.1", "cases": [
            {"case_id": "new", "response": {}, "expected_passed": False},
            {"case_id": "pass", "response": {"action": False, "changed": True}, "expected_passed": True}]})
        command = ("select-changes", before, after)
        self.assertEqual([row["case_id"] for row in self.call(*command)[1]["cases"]], ["new", "pass"])
        code, lost = self.call(*command, "--removed")
        self.assertEqual(code, 0)
        self.assertEqual(lost, {"suite_version": "1.1", "cases": old["cases"][1:]})
        replay = self.save("recovered.json", lost)
        self.assertEqual(self.call("run-suite", self.policy, replay, "--strict-exit")[0], 0)
        saved = Path(replay).read_bytes()
        self.assertEqual(self.call("select-changes", before, before, "--removed", "--output", replay)[0], 2)
        self.assertEqual(Path(replay).read_bytes(), saved)

    def test_assertion_groups_keep_missing_rules_and_unexpected_passes(self):
        missing = {"passed": False, "reason_code": "FIELD_MISSING"}
        passed = {"passed": True, "reason_code": "RULE_SATISFIED"}
        cases = [{"case_id": key, "response": {"action": False, "note": "private-value"},
                  "expected_passed": False, "expected_rules": {"r": missing, "gone": missing}}
                 for key in ("second", "first")]
        cases.append({"case_id": "third", "response": {}, "expected_passed": False,
                      "expected_rules": {"r": passed}})
        suite = self.save("group.json", {"suite_version": "1.1", "cases": cases})
        args = ("triage-suite", self.policy, suite, "--strict-exit")
        code, report = self.call(*args, "--group-assertions")
        self.assertEqual(code, 1)
        self.assertNotIn("private-value", json.dumps(report))
        self.assertEqual(report.pop("assertion_groups"), [
            {"rule_id": "gone", "expected_reason": "FIELD_MISSING", "actual_reason": None,
             "case_ids": ["second", "first"]},
            {"rule_id": "r", "expected_reason": "FIELD_MISSING", "actual_reason": "RULE_SATISFIED",
             "case_ids": ["second", "first"]},
            {"rule_id": "r", "expected_reason": "RULE_SATISFIED", "actual_reason": "FIELD_MISSING",
             "case_ids": ["third"]}])
        self.assertEqual(self.call(*args), (code, report))
        code, clean = self.call("triage-suite", self.policy, self.suite, "--group-assertions",
                                "--explain-assertions", "--strict-exit")
        self.assertEqual((code, clean["assertion_groups"]), (0, []))

    def test_triage_distinguishes_absent_rules_from_unexpected_passes(self):
        missing = {"passed": False, "reason_code": "FIELD_MISSING"}
        passed = {"passed": True, "reason_code": "RULE_SATISFIED"}
        suite = self.save("diagnosis.json", {"suite_version": "1.1", "cases": [
            {"case_id": "unexpected", "response": {"action": False, "note": "sample-value"},
             "expected_passed": False, "expected_rules": {"retired": missing, "r": missing}},
            {"case_id": "wrong-reason", "response": {}, "expected_passed": False, "expected_rules": {"r": passed}},
            {"case_id": "verdict", "response": {}, "expected_passed": True, "expected_rules": {"r": missing}}]})
        command = ("triage-suite", self.policy, suite, "--strict-exit")
        code, report = self.call(*command, "--explain-assertions")
        self.assertEqual(code, 1)
        self.assertNotIn("sample-value", json.dumps(report))
        self.assertEqual([item.pop("assertion_details") for item in report["mismatches"]], [
            [{"rule_id": "r", "expected": missing, "actual": passed},
             {"rule_id": "retired", "expected": missing, "actual": None}],
            [{"rule_id": "r", "expected": passed, "actual": missing}], []])
        self.assertEqual(self.call(*command), (code, report))
        self.assertEqual(self.call("triage-suite", self.policy, self.suite, "--explain-assertions", "--strict-exit")[0], 0)

    def test_gate_and_export_require_each_isolated_failure_reason(self):
        selection = self.save("rules.json", ["r"])
        gate = ("witness-gate", self.policy, self.suite, selection, "--strict-exit")
        self.assertTrue(self.call(*gate)[1]["ready"])
        flag = "--all-failure-reasons"
        code, report = self.call(*gate, flag)
        self.assertEqual(code, 1)
        self.assertEqual(report["missing_isolated_reasons"], {"r": ["VALUE_NOT_FALSE"]})
        result = self.root / "keep.json"
        result.write_bytes(b"old")
        export = ("witness-gate-suite", self.policy, self.suite, selection, flag)
        self.assertEqual(self.call(*export, "--output", str(result))[0], 2)
        self.assertEqual(result.read_bytes(), b"old")
        full = json.loads(Path(self.suite).read_text(encoding="utf-8"))
        for key in ("first", "second"):
            full["cases"].append({"case_id": key, "response": {"action": True}, "expected_passed": False})
        self.save("suite.json", full)
        code, ready = self.call(*gate, flag)
        self.assertEqual(code, 0)
        self.assertEqual(ready["witnesses"]["r"]["isolated_by_reason"],
                         {"FIELD_MISSING": "fail", "VALUE_NOT_FALSE": "first"})
        self.assertEqual(self.call(*export)[1]["cases"], full["cases"][:3])

    def test_restore_distinct_recovers_only_new_responses_and_preserves_existing_ids(self):
        one = {"case_id": "new", "response": {"action": False, "memo": 1}, "expected_passed": True}
        two = {**one, "case_id": "other"}
        original = json.loads(Path(self.suite).read_text(encoding="utf-8"))["cases"][0]
        prior = self.save("prior", {"suite_version": "1.1", "cases": [one, two]})
        args = ("suite-coverage", self.policy, self.suite, "--baseline", prior, "--restore-lost")
        now = json.loads(Path(self.suite).read_text(encoding="utf-8"))
        self.assertEqual(self.call(*args), (0, now))
        # Equal responses under two source IDs can only supply one distinct example.
        self.assertEqual(self.call(*args, "--restore-distinct", "5"), (0, now))
        self.save("prior", {"suite_version": "1.1", "cases": [original, one, two]})
        now["cases"].append({**now["cases"][0], "case_id": "new"})
        self.save("suite.json", now)
        self.assertEqual(self.call(*args, "--restore-distinct", "5"),
                         (0, {**now, "cases": now["cases"] + [two]}))
        now["cases"].append({**now["cases"][0], "case_id": "other"})
        self.save("suite.json", now)
        self.assertEqual(self.call(*args, "--restore-distinct", "2")[0], 2)
        self.assertEqual(self.call(*args, "--restore-distinct", "0")[0], 2)
        self.assertEqual(self.call(*args[:-1], "--restore-distinct", "2")[0], 2)

    def test_minimum_distinct_responses_gate_and_safe_reduction(self):
        args = ("--min-distinct", "2")
        cover = ("suite-coverage", self.policy, self.suite)
        code, data = self.call(*cover, *args, "--strict-exit")
        self.assertEqual(code, 1)
        self.assertEqual(data["rules"][0]["distinct_reason_counts"], {"FIELD_MISSING": 1, "RULE_SATISFIED": 1})
        self.assertEqual(self.call(*cover, *args, *args)[0], 2)
        self.assertEqual(self.call(*cover, *args, "--baseline", self.suite, "--restore-lost")[0], 2)
        target = self.root / "reviewed.json"
        target.write_bytes(b"reviewed")
        reduction = ("reduce-suite", self.policy, self.suite, "--output", str(target))
        self.assertEqual(self.call(*reduction, *args)[0], 2)
        self.assertEqual(target.read_bytes(), b"reviewed")
        self.assertEqual(self.call(*reduction, "--min-distinct", "1")[0], 0)
        self.assertEqual(json.loads(target.read_text()), json.loads(Path(self.suite).read_text()))

    def test_reduction_preserves_isolation_without_retaining_every_case(self):
        policy = self.save("pair.json", {"schema_version": "1.0", "policy_id": "pair",
            "rules": [{"rule_id": key, "kind": "false", "path": key} for key in ("x", "y")]})
        rows = [("pass", False, False), ("both", True, True), ("first", True, False),
                ("second", False, True), ("repeat", True, False)]
        cases = [{"case_id": name, "response": {"x": x, "y": y}, "expected_passed": not (x or y)}
                 for name, x, y in rows]
        source = self.save("pair-suite.json", {"suite_version": "1.0", "cases": cases})
        selection = self.save("selection.json", ["x", "y"])
        target = str(self.root / "reduced.json")
        reduce = ("reduce-suite", policy, source, "--output", target)
        gate = ("witness-gate", policy, target, selection, "--strict-exit")
        self.assertEqual(self.call(*reduce)[0], 0)
        self.assertEqual(self.call(*gate)[1]["missing_isolated_negative"], ["x", "y"])
        self.assertEqual(self.call(*reduce, "--preserve-witnesses")[0], 0)
        self.assertEqual(self.call(*gate)[0], 0)
        kept = json.loads(Path(target).read_text())["cases"]
        self.assertEqual(kept, [cases[0], cases[2], cases[3]])
        self.assertEqual(self.call("run-suite", policy, target, "--strict-exit")[0], 0)

        # A missing witness stays missing. A mismatching duplicate must still survive.
        cases[-1]["expected_passed"] = True
        partial = self.save("partial.json", {"suite_version": "1.0", "cases": cases[:3] + cases[-1:]})
        self.assertEqual(self.call("reduce-suite", policy, partial, "--preserve-witnesses", "--output", target)[0], 0)
        self.assertEqual(self.call(*gate)[1]["missing_isolated_negative"], ["y"])
        self.assertIn(cases[-1], json.loads(Path(target).read_text())["cases"])

    def test_include_witnesses_for_unchanged_removed_and_incomplete_rules(self):
        selection = self.save("rules.json", ["r"])
        removed = self.save("new.json", {"schema_version": "1.0", "policy_id": "new",
            "rules": [{"rule_id": "other", "kind": "false", "path": "action"}]})
        partial = self.save("partial.json", {"suite_version": "1.0", "cases": [
            {"case_id": "pass", "response": {"action": False}, "expected_passed": True}]})
        pair = {"isolated_negative": "fail", "applicable_positive": "pass"}
        gap = dict(pair, isolated_negative=None)
        for candidate, suite, before, after, status in (
            (self.policy, self.suite, pair, pair, 0),
            (removed, self.suite, pair, None, 1),
            (self.policy, partial, gap, gap, 1),
        ):
            args = ("compare-witness-gates", self.policy, candidate, suite, selection, "--require-ready")
            code, default = self.call(*args)
            self.assertEqual(code, status)
            self.assertNotIn("witnesses", default)
            expected = {"r": {"before": before, "after": after}}
            self.assertEqual(self.call(*args, "--include-witnesses"), (code, dict(default, witnesses=expected)))

    def test_require_candidate_readiness_distinguishes_shared_gaps_from_regressions(self):
        selection = self.save("rules.json", ["r"])
        missing = self.save("partial.json", {"suite_version": "1.0", "cases": [
            {"case_id": "ok", "response": {"action": False}, "expected_passed": True}]})
        args = ("compare-witness-gates", self.policy, self.policy, missing, selection)
        code, report = self.call(*args, "--strict-exit")
        self.assertEqual(code, 0)
        self.assertFalse(report["candidate_ready"])
        self.assertEqual(self.call(*args, "--require-ready"), (1, report))
        out = self.root / "comparison.json"
        self.assertEqual(self.call(*args, "--require-ready", "--strict-exit", "--output", str(out))[0], 1)
        self.assertEqual(json.loads(out.read_text()), report)
        self.assertEqual(self.call(*args[:3], self.suite, selection, "--require-ready")[0], 0)
        removed = self.save("new.json", {"schema_version": "1.0", "policy_id": "new",
            "rules": [{"rule_id": "other", "kind": "false", "path": "action"}]})
        code, report = self.call(*args[:2], removed, missing, selection, "--require-ready")
        self.assertEqual((code, report["removed_rules"]), (1, ["r"]))

    def test_comparison_suite_keeps_witnesses_for_both_policies(self):
        def policy(mode):
            return self.save(mode + ".json", {"schema_version": "1.2", "policy_id": "catalog", "rules": [
                {"rule_id": "serial", "path": "serial", "kind": "required_field",
                 "when": [{"path": "mode", "values": [mode]}]}]})

        old, new, partial, empty = map(policy, ("old", "new", "partial", "unused"))
        cases = [
            {"case_id": "ok-new", "response": {"mode": "new", "serial": 1}, "expected_passed": True},
            {"case_id": "bad-old", "response": {"mode": "old"}, "expected_passed": False,
             "expected_rules": {"serial": {"passed": False, "reason_code": "FIELD_MISSING"}}},
            {"case_id": "later", "response": {"mode": "old"}, "expected_passed": False},
            {"case_id": "ok-old", "response": {"mode": "old", "serial": 1}, "expected_passed": True},
            {"case_id": "bad-new", "response": {"mode": "new"}, "expected_passed": False},
            {"case_id": "ok-partial", "response": {"mode": "partial", "serial": 1}, "expected_passed": True}]
        suite = self.save("source.json", {"suite_version": "1.1", "cases": cases})
        selection = self.save("selected.json", ["serial"])
        small = self.root / "small.json"
        for candidate, indices, status in ((new, [0, 1, 3, 4], 0), (old, [1, 3], 0), (partial, [1, 3, 5], 1)):
            self.assertEqual(self.call("witness-comparison-suite", old, candidate, suite, selection,
                                       "--output", str(small))[0], 0)
            self.assertEqual(json.loads(small.read_text()), {"suite_version": "1.1", "cases": [cases[i] for i in indices]})
            args = ("compare-witness-gates", old, candidate)
            original = self.call(*args, suite, selection, "--strict-exit")
            self.assertEqual(original[0], status)
            self.assertEqual(self.call(*args, str(small), selection, "--strict-exit"), original)
        before = small.read_bytes()
        self.assertEqual(self.call("witness-comparison-suite", empty, empty, suite, selection,
                                   "--output", str(small))[0], 2)
        self.assertEqual(small.read_bytes(), before)

    def test_witness_replacement_reports_ids_without_failing_the_gate(self):
        def policy(mode):
            return self.save(mode + ".json", {"schema_version": "1.2", "policy_id": "catalog", "rules": [
                {"rule_id": "serial", "path": "serial", "kind": "required_field",
                 "when": [{"path": "mode", "values": [mode]}]}]})

        before, after = policy("old"), policy("new")
        suite = self.save("replacement.json", {"suite_version": "1.0", "cases": [
            {"case_id": "ok-old", "response": {"mode": "old", "serial": "SYNTHETIC"}, "expected_passed": True},
            {"case_id": "ok-new", "response": {"mode": "new", "serial": 1}, "expected_passed": True},
            {"case_id": "bad-old", "response": {"mode": "old"}, "expected_passed": False},
            {"case_id": "bad-new", "response": {"mode": "new"}, "expected_passed": False}]})
        for candidate in (before, after):
            code, report = self.call("compare-witness-gates", before, candidate, suite, "-", "--strict-exit",
                                     stdin='["serial"]')
            self.assertEqual(code, 0)
            self.assertTrue(report["candidate_ready"])
            self.assertEqual(report["witness_changes"], {} if candidate == before else {"serial": {
                "before": {"isolated_negative": "bad-old", "applicable_positive": "ok-old"},
                "after": {"isolated_negative": "bad-new", "applicable_positive": "ok-new"}}})
            self.assertNotIn("SYNTHETIC", json.dumps(report))

    def test_compare_partial_witness_repairs(self):
        names = ["serial", "lot"]
        selection = json.dumps(names)

        def policy(enabled):
            return {"schema_version": "1.2", "policy_id": "catalog", "rules": [
                {"rule_id": name, "path": name, "kind": "required_field",
                 "when": [{"path": "mode", "values": [name if name == enabled else "unused"]}]}
                for name in names]}

        base = self.save("base.json", policy(None))
        suite = self.save("cases.json", {"suite_version": "1.1", "cases": [
            {"case_id": "good", "response": {"mode": "serial", "serial": 1}, "expected_passed": True},
            {"case_id": "bad", "response": {"mode": "serial"}, "expected_passed": False}]})
        for removed in (False, True):
            partial = policy("serial")
            if removed:
                partial["rules"].pop()
            candidate = self.save("candidate.json", partial)
            code, report = self.call("compare-witness-gates", base, candidate, suite, "-", "--strict-exit",
                                     stdin=selection)
            self.assertEqual(code, 1 if removed else 0)
            self.assertFalse(report["candidate_ready"])
            self.assertEqual(report["removed_rules"], ["lot"] if removed else [])
            self.assertEqual(list(report["witness_changes"]), ["serial"])
            self.assertEqual(report["witness_changes"]["serial"]["before"],
                             {"isolated_negative": None, "applicable_positive": None})
            for kind in ("isolated_negative", "applicable_positive"):
                self.assertEqual(report["gained_" + kind], ["serial"])
                self.assertEqual(report["missing_" + kind], [] if removed else ["lot"])

    def test_compare_selected_witness_gates_tracks_both_sides_and_removals(self):
        rule = {"rule_id": "serial", "kind": "required_field", "path": "serial"}
        policy = {"policy_id": "catalog", "schema_version": "1.2", "rules": [rule]}
        base = self.save("base.json", policy)
        suite = self.save("fixtures.json", {"suite_version": "1.0", "cases": [
            {"case_id": "good", "response": {"serial": "SYNTHETIC", "mode": "review"}, "expected_passed": True},
            {"case_id": "bad", "response": {"mode": "active"}, "expected_passed": False}]})

        def candidate(mode):
            guarded = {**rule, "when": [{"path": "mode", "values": [mode]}]}
            return self.save(mode + ".json", {**policy, "policy_id": mode, "rules": [guarded]})

        active, review = candidate("active"), candidate("review")
        other = self.save("other.json", {**policy, "rules": [{**rule, "rule_id": "renamed"}]})
        self.assertEqual(self.call("compare-witnesses", base, active, suite, "--strict-exit")[0], 0)
        for old, new, negative, positive, removed in (
            (base, active, [], ["serial"], []),
            (base, review, ["serial"], [], []),
            (base, other, [], [], ["serial"]),
            (active, active, [], [], []),
            (active, base, [], [], []),
        ):
            with self.subTest(old=old, new=new):
                code, report = self.call("compare-witness-gates", old, new, suite, "-", "--strict-exit",
                                         stdin='["serial"]')
                retained = not (negative or positive or removed)
                self.assertEqual(code, 0 if retained else 1)
                self.assertEqual(report["baseline_ready"], old == base)
                self.assertEqual(report["candidate_ready"], new == base)
                self.assertEqual(report["retained_witnesses"], retained)
                self.assertEqual(report["lost_isolated_negative"], negative)
                self.assertEqual(report["lost_applicable_positive"], positive)
                self.assertEqual(report["removed_rules"], removed)
                self.assertEqual(report["gained_applicable_positive"], ["serial"] if new == base else [])
                self.assertEqual(report["gained_isolated_negative"], [])
                self.assertNotIn("SYNTHETIC", json.dumps(report))
        replacement = json.loads(Path(suite).read_text(encoding="utf-8"))
        replacement["cases"].append({"case_id": "also-good", "response": {"serial": "SYNTHETIC", "mode": "active"},
                                     "expected_passed": True})
        code, report = self.call("compare-witness-gates", base, active, self.save("extra.json", replacement),
                                 "-", "--strict-exit", stdin='["serial"]')
        self.assertEqual((code, report["candidate_ready"], report["lost_applicable_positive"]), (0, True, []))
        output = self.root / "previous.json"
        output.write_bytes(b"previous")
        for selection in ('["serial", "serial"]', '["unknown"]'):
            code, _ = self.call("compare-witness-gates", base, active, suite, "-", "--output", str(output),
                                stdin=selection)
            self.assertEqual((code, output.read_bytes()), (2, b"previous"))

    def test_incomplete_witness_exports_identify_each_gap_and_preserve_previous_output(self):
        policy = self.save("catalog.json", {"schema_version": "1.2", "policy_id": "catalog", "rules": [
            {"rule_id": "title", "kind": "required_field", "path": "title"},
            {"rule_id": "serial", "kind": "required_field", "path": "serial"},
            {"rule_id": "lot", "kind": "required_field", "path": "lot",
             "when": [{"path": "mode", "values": ["batch"]}]},
        ]})
        suite = self.save("incomplete.json", {"suite_version": "1.0", "cases": [
            {"case_id": "no-serial", "response": {"title": "synthetic value"}, "expected_passed": False},
        ]})
        output = self.root / "saved.json"
        output.write_bytes(b"previous")
        for command, selection, message in (
            ("witness-gate-suite", ["title", "serial", "lot"],
             "Missing isolated failures for lot, title. Missing applicable passes for lot, serial."),
            ("witness-gate-suite", ["serial"], "Missing applicable passes for serial."),
            ("witness-gate-suite", ["title"], "Missing isolated failures for title."),
            ("witness-subset", ["title", "serial", "lot"], "Missing isolated failures for lot, title."),
        ):
            with self.subTest(command=command, selection=selection):
                code, result = self.call(command, policy, suite, "-", "--output", str(output),
                                         stdin=json.dumps(selection))
                self.assertEqual(code, 2)
                self.assertEqual(result, {"error": {"code": "INVALID_WORKFLOW", "message": message}})
                self.assertEqual(output.read_bytes(), b"previous")

        code, subset = self.call("witness-subset", policy, suite, "-", stdin='["serial"]')
        self.assertEqual(code, 0)
        self.assertEqual(subset, json.loads(Path(suite).read_text(encoding="utf-8")))

    def test_output_guard_precedes_read_and_protects_inputs_and_hardlinks(self):
        for target in ("-", self.policy, str(Path(self.policy).parent / "." / "policy.json")):
            with patch("constitutional_agent_testbench.cli._load_json_argument", side_effect=AssertionError("read")):
                self.assertEqual(self.call("inspect-policy", self.policy, "--output", target)[0], 2)
        alias = self.root / "hardlink.json"
        os.link(self.policy, alias)
        self.assertEqual(self.call("inspect-policy", self.policy, "--output", str(alias))[0], 2)
        self.assertIn("rules", json.loads(Path(self.policy).read_text()))

    def test_atomic_failure_keeps_previous_output_and_cleans_temporary_file(self):
        output = self.root / "saved.json"
        output.write_bytes(b"previous")
        with patch("constitutional_agent_testbench.common.os.replace", side_effect=OSError()):
            with self.assertRaises(JsonOutputError):
                write_json(output, {"complete": True})
        self.assertEqual(output.read_bytes(), b"previous")
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["policy.json", "saved.json", "suite.json"])

    def test_multiple_stdin_unknown_selection_and_nonfinite_fail_closed(self):
        self.assertEqual(self.call("merge-suites", "-", "-")[0], 2)
        self.assertEqual(self.call("select-suite", self.suite, "-", stdin='["unknown"]')[0], 2)
        self.assertEqual(self.call("inspect-suite", "-", stdin='{"x":NaN}')[0], 2)
        self.assertEqual(self.call("replay", "-", stdin='{"replay_version":"1.0","replay_version":"1.0"}')[0], 2)

    def test_command_inventory_and_suite_operations(self):
        for command, inputs in (("inspect-policy", (self.policy,)), ("inspect-suite", (self.suite,)),
                                ("triage-suite", (self.policy, self.suite)), ("reduce-suite", (self.policy, self.suite))):
            self.assertEqual(self.call(command, *inputs)[0], 0)
        code, receipt = self.call("create-suite-receipt", self.policy, self.suite)
        self.assertEqual(code, 0)
        self.assertEqual(self.call("verify-suite-receipt", self.policy, self.suite, "-", "--strict-exit",
                                   stdin=json.dumps(receipt))[0], 0)
        code, selected = self.call("select-suite", self.suite, "-", stdin='["pass"]')
        self.assertEqual(code, 0)
        self.assertEqual(len(selected["cases"]), 1)


class AtomicExportPermissionsTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix" and hasattr(os, "fchmod"), "POSIX file modes unavailable")
    def test_existing_regular_mode_preserved_without_special_bits(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "shared.json"
            output.write_text("previous")
            output.chmod(0o2640)
            if stat.S_IMODE(output.stat().st_mode) != 0o2640:
                self.skipTest("filesystem cannot retain requested mode")
            write_json(output, {"complete": True})
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o640)
            self.assertEqual(json.loads(output.read_text()), {"complete": True})

    @unittest.skipUnless(os.name == "posix" and hasattr(os, "fchmod"), "POSIX file modes unavailable")
    def test_new_file_is_private_and_symlink_target_is_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "private.json"
            write_json(output, {})
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
            target = root / "target.json"
            target.write_text("unchanged")
            target.chmod(0o644)
            link = root / "link.json"
            link.symlink_to(target)
            write_json(link, {"new": True})
            self.assertFalse(link.is_symlink())
            self.assertEqual(stat.S_IMODE(link.stat().st_mode), 0o600)
            self.assertEqual(target.read_text(), "unchanged")
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
