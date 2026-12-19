"""Value-free inspection for policy and fixture authors."""

from collections import Counter
from typing import Any

from .common import canonical_json
from .evaluator import FAILURE_REASON_BY_KIND
from .policy import Policy, validate_policy
from .workflow import bounded_artifact
from .suite import validate_suite


def inspect_policy(policy: Policy | dict[str, Any]) -> dict[str, Any]:
    """Inventory declared paths and relationships without copying constraint values."""
    current = validate_policy(policy)
    paths = sorted({rule.path for rule in current.rules})
    return bounded_artifact({"policy_id": current.policy_id, "schema_version": current.schema_version,
            "rule_count": len(current.rules), "path_count": len(paths),
            "kind_counts": dict(sorted(Counter(rule.kind for rule in current.rules).items())),
            "paths": [{"path": path,
                       "rule_ids": [r.rule_id for r in current.rules if r.path == path],
                       "ancestor_paths": [p for p in paths if path.startswith(p + ".")]}
                      for path in paths]})


def _explain_group(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    if len({case["expected_passed"] for case in cases}) > 1:
        findings.append({"kind": "verdict", "case_ids": [case["case_id"] for case in cases]})
    # Only authors who asserted the same rule can disagree over its outcome.
    rules: dict[str, dict[str, Any]] = {}
    for case in cases:
        for key, value in sorted(case.get("expected_rules", {}).items()):
            rules.setdefault(key, {})[case["case_id"]] = value
            if case["expected_passed"] and not value["passed"]:
                findings.append({"kind": "impossible_pass", "rule_id": key, "case_ids": [case["case_id"]]})
    for key, assertions in sorted(rules.items()):
        if len({(row["passed"], row["reason_code"]) for row in assertions.values()}) > 1:
            findings.append({"kind": "rule", "rule_id": key, "case_ids": list(assertions)})
    return findings


def inspect_suite(suite: Any, *, explain_conflicts: bool = False) -> dict[str, Any]:
    """Identify duplicate inputs and contradictory expectations without response values."""
    fixtures = validate_suite(suite)
    groups: dict[str, list[dict[str, Any]]] = {}
    for case in fixtures["cases"]:
        groups.setdefault(canonical_json(case["response"]), []).append(case)
    # An explicitly failed rule cannot coexist with an overall pass under
    # any policy, even when there is no second case to compare.
    contradictory_cases = [
        case["case_id"] for case in fixtures["cases"]
        if case["expected_passed"] and any(not row["passed"] for row in case.get("expected_rules", {}).values())
    ]
    contradictions = set(contradictory_cases)
    duplicates = []
    for cases in groups.values():
        if len(cases) > 1:
            conflict = (len({case["expected_passed"] for case in cases}) > 1
                        or any(case["case_id"] in contradictions for case in cases))
            asserted: dict[str, Any] = {}
            for case in cases:
                for identifier, assertion in case.get("expected_rules", {}).items():
                    if identifier in asserted and asserted[identifier] != assertion:
                        conflict = True
                    asserted[identifier] = assertion
            duplicates.append({"case_ids": [case["case_id"] for case in cases],
                               "conflicting_expectations": conflict})
    report: dict[str, Any] = {"suite_version": fixtures["suite_version"],
        "case_count": len(fixtures["cases"]), "unique_response_count": len(groups),
        "expected_pass_count": sum(case["expected_passed"] for case in fixtures["cases"]),
        "duplicate_responses": duplicates,
        "contradictory_case_ids": contradictory_cases,
        "consistent_expectations": not contradictory_cases and not any(
            group["conflicting_expectations"] for group in duplicates)}
    if explain_conflicts:
        report["conflicts"] = [row for group in groups.values() for row in _explain_group(group)]
    return bounded_artifact(report)


def diff_suites(suite: Any, incoming: Any) -> dict[str, Any]:
    """Report changes by stable case ID, never by copying candidate values."""
    left, right = validate_suite(suite), validate_suite(incoming)
    old = {case["case_id"]: case for case in left["cases"]}
    new = {case["case_id"]: case for case in right["cases"]}
    modified = []
    for identifier in sorted(old.keys() & new.keys()):
        changed = [field for field in ("response", "expected_passed", "expected_rules")
                   if (field in old[identifier]) != (field in new[identifier])
                   or canonical_json(old[identifier].get(field)) != canonical_json(new[identifier].get(field))]
        if changed:
            modified.append({"case_id": identifier, "changed_fields": changed})
    old_ids, new_ids = list(old), list(new)
    shared_ids = set(old_ids) & set(new_ids)
    return bounded_artifact({"added": sorted(new.keys() - old.keys()),
        "removed": sorted(old.keys() - new.keys()), "modified": modified,
        # Added and removed ids are already listed. Reordering means the shared
        # cases changed relative order, not that the full id lists differ.
        "order_changed": [case_id for case_id in old_ids if case_id in shared_ids]
        != [case_id for case_id in new_ids if case_id in shared_ids],
        "version_changed": left["suite_version"] != right["suite_version"],
        "identical": canonical_json(left) == canonical_json(right), "values_included": False})


def audit_assertions(policy: Policy | dict[str, Any], suite: Any) -> dict[str, Any]:
    """Check assertion references and logical consistency without evaluating responses."""
    current, fixtures = validate_policy(policy), validate_suite(suite)
    rules = {rule.rule_id: rule for rule in current.rules}
    cases = []
    for case in fixtures["cases"]:
        assertions = case.get("expected_rules", {})
        unknown = sorted(assertions.keys() - rules.keys())
        invalid = sorted(identifier for identifier in assertions.keys() & rules.keys()
                         if assertions[identifier]["reason_code"] not in
                         {"RULE_SATISFIED", "FIELD_MISSING",
                          FAILURE_REASON_BY_KIND.get(rules[identifier].kind)}
                         | ({"RULE_NOT_APPLICABLE"} if rules[identifier].when else set()))
        missing = sorted(rules.keys() - assertions.keys())
        # Unknown identifiers are reported separately. A stale rule that is
        # asserted as failed does not contradict the verdict of the declared rules.
        known_failed = any(not assertions[identifier]["passed"]
                           for identifier in assertions.keys() & rules.keys())
        contradiction = ((case["expected_passed"] and known_failed)
                         or (not case["expected_passed"] and not missing
                             and all(assertions[key]["passed"] for key in rules)))
        cases.append({"case_id": case["case_id"], "unknown_rule_ids": unknown,
                      "incompatible_reason_rule_ids": invalid, "unasserted_rule_ids": missing,
                      "contradictory_verdict": contradiction})
    return bounded_artifact({"policy_id": current.policy_id, "case_count": len(cases), "cases": cases,
        "assertions_compatible": not any(c["unknown_rule_ids"] or c["incompatible_reason_rule_ids"]
                                         or c["contradictory_verdict"] for c in cases),
        "fully_asserted": all(not c["unasserted_rule_ids"] for c in cases), "values_included": False})
