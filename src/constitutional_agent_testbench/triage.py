"""Compact value-free regression diagnosis over the unchanged evaluator."""
from typing import Any

from .policy import Policy
from .suite import evaluate_suite
from .workflow import bounded_artifact


def triage_suite(policy: Policy | dict[str, Any], suite: Any, *,
                 explain_assertions: bool = False, group_assertions: bool = False) -> dict[str, Any]:
    """Group observed rule failures only among cases that violated their assertions."""
    report = evaluate_suite(policy, suite)
    mismatches: list[dict[str, Any]] = []
    groups: dict[tuple[str, str, str], list[str]] = {}
    assertions: dict[tuple[str, str, str], list[str]] = {}
    for index, case in enumerate(report["cases"]):
        if case["matches_expectation"]:
            continue
        failed = [row for row in case["evaluation"]["rule_results"] if not row["passed"]]
        mismatches.append({"case_id": case["case_id"], "expected_passed": case["expected_passed"],
            "actual_passed": case["evaluation"]["passed"],
            "failed_rule_ids": [row["rule_id"] for row in failed],
            "rule_assertion_mismatches": case.get("rule_assertion_mismatches", [])})
        if explain_assertions or group_assertions:
            expected = suite["cases"][index].get("expected_rules", {})
            actual = {row["rule_id"]: {"passed": row["passed"], "reason_code": row["reason_code"]}
                      for row in case["evaluation"]["rule_results"]}
            details = [
                {"rule_id": key, "expected": dict(expected[key]), "actual": actual.get(key)}
                for key in mismatches[-1]["rule_assertion_mismatches"]
            ]
            if explain_assertions:
                mismatches[-1]["assertion_details"] = details
            if group_assertions:
                for key in mismatches[-1]["rule_assertion_mismatches"]:
                    observed = actual[key]["reason_code"] if key in actual else ""
                    group = (key, expected[key]["reason_code"], observed)
                    assertions.setdefault(group, []).append(case["case_id"])
        for row in failed:
            groups.setdefault((row["rule_id"], row["path"], row["reason_code"]), []).append(case["case_id"])
    result: dict[str, Any] = {"policy_id": report["policy_id"], "case_count": report["case_count"],
        "matches_expectations": report["matches_expectations"], "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "failure_groups": [{"rule_id": key[0], "path": key[1], "reason_code": key[2], "case_ids": groups[key]}
                           for key in sorted(groups)], "values_included": False}
    if group_assertions:
        result["assertion_groups"] = [
            {"rule_id": rule, "expected_reason": expected_code, "actual_reason": observed or None,
             "case_ids": ids}
            for (rule, expected_code, observed), ids in sorted(assertions.items())
        ]
    return bounded_artifact(result)


def check_suite(policy: Policy | dict[str, Any], suite: Any) -> dict[str, Any]:
    """Combine existing diagnostics into a value-free local regression preflight."""
    from .policy import validate_policy
    from .suite import validate_suite
    from .authoring import lint_policy
    from .inspection import inspect_suite, audit_assertions
    current, fixtures = validate_policy(policy), validate_suite(suite)
    lint = lint_policy(current)
    inventory = inspect_suite(fixtures)
    assertions = audit_assertions(current, fixtures)
    regression = triage_suite(current, fixtures)
    checks = {"no_policy_conflicts": not lint["has_conflicts"],
              "consistent_expectations": inventory["consistent_expectations"],
              "compatible_assertions": assertions["assertions_compatible"],
              "matches_expectations": regression["matches_expectations"]}
    return bounded_artifact({"policy_id": current.policy_id, "ready": all(checks.values()),
        "checks": checks, "policy_findings": lint["findings"],
        "duplicate_responses": inventory["duplicate_responses"],
        "assertions": assertions, "regressions": regression,
        "scope": "local fixture preflight; not a safety or satisfiability proof"})
