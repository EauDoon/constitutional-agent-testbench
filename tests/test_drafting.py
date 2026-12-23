import json
import random
import unittest

from constitutional_agent_testbench import WorkflowInputError, draft_policy, evaluate_response
from constitutional_agent_testbench.policy import PolicyValidationError


def _rules(policy):
    return {rule["path"]: {key: value for key, value in rule.items() if key not in ("rule_id", "path")}
            for rule in policy["rules"]}


class DraftPolicyTests(unittest.TestCase):
    def test_few_responses_declare_presence_and_type_only(self):
        policy = draft_policy([{"decision": "approve", "blocked": False, "count": 1},
                               {"decision": "approve", "blocked": False, "count": 1.5}])
        self.assertEqual(_rules(policy), {
            "decision": {"kind": "type", "types": ["string"]},
            "blocked": {"kind": "type", "types": ["boolean"]},
            "count": {"kind": "type", "types": ["number"]}})
        self.assertEqual([rule["rule_id"] for rule in policy["rules"]],
                         ["decision.type", "blocked.type", "count.type"])

    def test_repeated_values_become_constraints_from_four_responses(self):
        responses = [{"decision": word, "blocked": False, "errors": [], "note": f"text {index}"}
                     for index, word in enumerate(("approve", "deny", "deny", "approve"))]
        self.assertEqual(_rules(draft_policy(responses)), {
            "decision": {"kind": "one_of", "values": ["approve", "deny"]},
            "blocked": {"kind": "false"},
            "errors": {"kind": "empty_list"},
            "note": {"kind": "type", "types": ["string"]}})

    def test_a_value_seen_once_is_never_promoted_to_an_allowed_set(self):
        responses = [{"decision": word} for word in ("approve", "approve", "approve", "escalate")]
        self.assertEqual(_rules(draft_policy(responses)),
                         {"decision": {"kind": "type", "types": ["string"]}})

    def test_nested_fields_replace_their_parent_and_optional_fields_are_only_noted(self):
        report = draft_policy([{"meta": {"id": 1, "note": "x"}, "odd key": {"a": 1}},
                               {"meta": {"id": 2}, "odd key": {"a": 1}}], policy_id="p", with_notes=True)
        self.assertEqual(_rules(report["policy"]), {"meta.id": {"kind": "type", "types": ["integer"]}})
        self.assertEqual((report["policy"]["policy_id"], report["sometimes_present"],
                          report["unaddressable_under"], report["values_considered"]),
                         ("p", ["meta.note"], ["$"], False))
        self.assertNotIn("odd key", json.dumps(report))

    def test_a_field_of_every_type_is_only_required(self):
        values = (None, True, 1, 1.5, "a", [], {})
        self.assertEqual(_rules(draft_policy([{"a": value} for value in values])),
                         {"a": {"kind": "required_field"}})

    def test_every_sample_passes_its_own_draft(self):
        rng = random.Random(7)
        values = (None, True, False, 0, 1, 2.5, "", "a", "b", [], [1], {}, {"x": 1}, {"x": "a", "-": 2})
        for _ in range(300):
            responses = [{key: rng.choice(values) for key in ("a", "b", "_c", "d-e") if rng.random() < 0.95}
                         | {"always": rng.choice(values)} for _ in range(rng.randint(1, 9))]
            policy = draft_policy(responses)
            for response in responses:
                self.assertTrue(evaluate_response(policy, response)["passed"], (policy, response))

    def test_a_path_of_underscores_still_gets_a_valid_rule_id(self):
        policy = draft_policy([{"_": {"a": 1, "_-": {"_": 2}}, "__": 3}])
        self.assertEqual([(rule["path"], rule["rule_id"]) for rule in policy["rules"]],
                         [("_.a", "a.type"), ("_._-._", "field.type"), ("__", "field.type-2")])

    def test_the_size_limit_counts_the_data_and_not_its_indentation(self):
        nested = [[[[1] * 9] * 9] * 9] * 9
        for _ in range(18):
            nested = [nested]
        responses = [{"a": nested}, {"a": nested * 2}]
        self.assertLess(len(json.dumps(responses)), 1_000_000)
        self.assertGreater(len(json.dumps(responses, indent=2)), 1_000_000)
        self.assertEqual(_rules(draft_policy(responses)), {"a": {"kind": "type", "types": ["array"]}})
        with self.assertRaises(WorkflowInputError):
            draft_policy([{"a": "x" * 1_000_000}])

    def test_unusable_samples_are_refused(self):
        for responses in ({}, [], [1], [{"a": 1}, {"b": 1}], [{}], [{"not addressable": 1}],
                          [{f"f{index}": 1 for index in range(257)}], [{"a": 1}] * 1001):
            with self.subTest(responses=str(responses)[:40]), self.assertRaises(WorkflowInputError):
                draft_policy(responses)
        with self.assertRaises(PolicyValidationError):
            draft_policy([{"a": 1}], policy_id="not valid")


if __name__ == "__main__":
    unittest.main()
