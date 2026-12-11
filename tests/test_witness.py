"""Public isolation workflows never expose candidate values in diagnostic reports."""
import copy
import json
import unittest

from constitutional_agent_testbench import compare_witnesses, witness_gate, witness_gate_suite, witness_map, witness_subset, WorkflowInputError


def rule(key):
    return {"rule_id": key, "kind": "required_field", "path": key}


POLICY = {"policy_id": "original", "schema_version": "1.2", "rules": [
    rule("a"), rule("b"), rule("c"), {**rule("guarded"), "when": [{"path": "mode", "values": ["on"]}]}]}
SUITE = {"suite_version": "1.1", "cases": [
    {"case_id": "all", "response": {"a": 1, "b": 2, "c": "PRIVATE"}, "expected_passed": True},
    {"case_id": "a-only", "response": {"b": 2, "c": 3}, "expected_passed": False, "expected_rules": {}},
    {"case_id": "bc", "response": {"a": 1}, "expected_passed": False},
]}


class WitnessTests(unittest.TestCase):
    def test_gate_suite_retains_both_sides_and_deduplicates_shared_cases(self):
        policy = {"policy_id": "two", "schema_version": "1.2", "rules": [rule("a"), rule("b")]}
        suite = copy.deepcopy(SUITE)
        suite["cases"].append({**suite["cases"][0], "case_id": "another-pass"})
        original = copy.deepcopy(suite)
        subset = witness_gate_suite(policy, suite, ["b", "a"])
        self.assertEqual(subset["cases"], original["cases"][:3])
        self.assertTrue(witness_gate(policy, subset, ["a", "b"])["ready"])
        subset["cases"].clear()
        self.assertEqual(suite, original)
        with self.assertRaises(WorkflowInputError):
            witness_gate_suite(POLICY, SUITE, ["guarded"])
        with self.assertRaises(WorkflowInputError):
            witness_gate_suite(POLICY, witness_subset(POLICY, SUITE, ["a"]), ["a"])

    def test_gate_names_each_selected_rule_and_its_first_applicable_cases(self):
        ready = witness_gate(POLICY, SUITE, ["a"])
        self.assertEqual(ready["witnesses"], {"a": {"isolated_negative": "a-only", "applicable_positive": "all"}})
        partial = witness_gate(POLICY, SUITE, ["guarded", "b"])
        self.assertFalse(partial["ready"])
        self.assertEqual(partial["witnesses"], {
            "b": {"isolated_negative": None, "applicable_positive": "all"},
            "guarded": {"isolated_negative": None, "applicable_positive": None}})
        self.assertNotIn("PRIVATE", json.dumps(partial))
        handoff = witness_gate_suite(POLICY, SUITE, ["a"])
        self.assertEqual(witness_gate(POLICY, handoff, ["a"]), ready)

    def test_map_distinguishes_guard_skip_masking_and_sole_failure(self):
        result = witness_map(POLICY, SUITE)
        self.assertEqual(result["never_applicable"], ["guarded"])
        self.assertEqual(result["never_failed"], ["guarded"])
        self.assertEqual(result["only_failed_together"], ["b", "c"])
        self.assertEqual(result["identical_nonempty_failure_sets"], [["b", "c"]])
        self.assertEqual(result["rules"][0]["first_isolated_case"], "a-only")
        self.assertEqual(result["rules"][0]["satisfied_count"], 2)
        self.assertEqual(result["failure_cohorts"][0], {"failed_rule_ids": [], "case_ids": ["all"]})
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertFalse(witness_gate(POLICY, SUITE, ["b", "guarded"])["ready"])
        self.assertEqual(witness_gate(POLICY, SUITE, ["guarded"])["missing_applicable_positive"], ["guarded"])
        self.assertTrue(witness_gate(POLICY, SUITE, ["a"])["ready"])

    def test_subset_owns_copies_and_rejects_incomplete_or_invalid_selections(self):
        subset = witness_subset(POLICY, SUITE, ["a"])
        self.assertEqual(subset["cases"], [SUITE["cases"][1]])
        subset["cases"][0]["response"]["b"] = False
        self.assertEqual(SUITE["cases"][1]["response"]["b"], 2)
        with self.assertRaises(WorkflowInputError):
            witness_subset(POLICY, SUITE, ["a", "b"])
        for bad in (None, [], ["unknown"], [["a"]], ["a", "a"], [False]):
            with self.assertRaises(WorkflowInputError):
                witness_gate(POLICY, SUITE, bad)

    def test_migration_reports_removed_and_changed_witnesses(self):
        candidate = copy.deepcopy(POLICY)
        candidate["rules"][1] = {**rule("x"), "path": "a"}
        report = compare_witnesses(POLICY, candidate, SUITE)
        self.assertEqual(report["added_rules"], ["x"])
        self.assertEqual(report["removed_rules"], ["b"])
        self.assertFalse(report["retained_isolation"])
        self.assertEqual(report["changes"][0], {"rule_id": "a", "gained": [], "lost": ["a-only"], "lost_last_witness": True})
        self.assertEqual(report["changes"][1]["gained"], ["bc"])
        self.assertTrue(compare_witnesses(POLICY, POLICY, SUITE)["retained_isolation"])
