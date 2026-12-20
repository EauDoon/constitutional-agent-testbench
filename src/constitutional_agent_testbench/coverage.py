"""Observed rule outcomes over explicit fixtures, not empirical safety claims."""

from typing import Any

from .evaluator import (FAILURE_REASON_BY_KIND, REASON_MISSING, REASON_NOT_APPLICABLE,
                        REASON_SATISFIED)
from .policy import Policy, validate_policy
from .common import canonical_json
from .suite import MAX_SUITE_CASES, evaluate_suite, validate_suite
from .workflow import WorkflowInputError, bounded_artifact


def reachable_reason_codes(kind: str, guarded: bool = False) -> list[str]:
    """Every reason code a valid rule of this kind can emit, sorted.

    All of them are reachable for every valid rule: a schema 1.1 type list that
    admits every JSON value is rejected, so its failure code can always fire.
    A schema 1.2 rule with a ``when`` guard can also be not applicable.
    """

    codes = {REASON_SATISFIED, REASON_MISSING}
    if kind in FAILURE_REASON_BY_KIND:
        codes.add(FAILURE_REASON_BY_KIND[kind])
    if guarded:
        codes.add(REASON_NOT_APPLICABLE)
    return sorted(codes)


def _response_ids(fixtures: dict[str, Any], minimum: int) -> list[int]:
    """Group equal canonical responses, independent of case IDs and assertions."""
    if type(minimum) is not int or not 1 <= minimum <= MAX_SUITE_CASES:
        raise WorkflowInputError(f"Minimum distinct responses must be between 1 and {MAX_SUITE_CASES}.")
    seen: dict[str, int] = {}
    return [seen.setdefault(canonical_json(case["response"]), index)
            for index, case in enumerate(fixtures["cases"])]


def suite_coverage(policy: Policy | dict[str, Any], suite: Any, *,
                   min_distinct: int | None = None) -> dict[str, Any]:
    """Count observed rule pass/fail and reason-code coverage on a validated suite."""
    current = validate_policy(policy)
    guarded = {rule.rule_id for rule in current.rules if rule.when}
    report = evaluate_suite(current, suite)
    rules: dict[str, dict[str, Any]] = {}
    identities = _response_ids(validate_suite(suite), min_distinct) if min_distinct is not None else []
    samples: dict[tuple[str, str], set[int]] = {}
    for index, case in enumerate(report["cases"]):
        for item in case["evaluation"]["rule_results"]:
            if identities:
                samples.setdefault((item["rule_id"], item["reason_code"]), set()).add(identities[index])
            row = rules.setdefault(item["rule_id"], {"rule_id": item["rule_id"],
                "path": item["path"], "kind": item["kind"], "passed_cases": 0,
                "failed_cases": 0, "reason_counts": {}})
            row["passed_cases" if item["passed"] else "failed_cases"] += 1
            reasons = row["reason_counts"]
            reasons[item["reason_code"]] = reasons.get(item["reason_code"], 0) + 1
    rows = sorted(rules.values(), key=lambda row: row["rule_id"])
    for row in rows:
        row["both_outcomes_observed"] = row["passed_cases"] > 0 and row["failed_cases"] > 0
        row["unexercised_reason_codes"] = [code for code in reachable_reason_codes(row["kind"], row["rule_id"] in guarded)
                                           if code not in row["reason_counts"]]
    extra: dict[str, Any] = {}
    if min_distinct is not None:
        gaps = []
        for row in rows:
            counts = {code: len(samples[row["rule_id"], code]) for code in sorted(row["reason_counts"])}
            row["distinct_reason_counts"] = counts
            for code, count in counts.items():
                if count < min_distinct:
                    gaps.append({"rule_id": row["rule_id"], "reason_code": code,
                                 "distinct": count, "shortfall": min_distinct - count})
        extra = {"minimum_distinct": min_distinct, "underrepresented_reasons": gaps}
    return {**extra, "policy_id": report["policy_id"], "case_count": report["case_count"],
            "rules": rows, "rules_with_both_outcomes": sum(row["both_outcomes_observed"] for row in rows),
            "unexercised_failures": [row["rule_id"] for row in rows if not row["failed_cases"]],
            "unexercised_passes": [row["rule_id"] for row in rows if not row["passed_cases"]],
            "rules_with_all_reason_codes": sum(not row["unexercised_reason_codes"] for row in rows),
            "rules_missing_reason_codes": [row["rule_id"] for row in rows
                                           if row["unexercised_reason_codes"]],
            "coverage_scope": "observed fixture outcomes only"}


def _observations(case: dict[str, Any]) -> set[tuple[str, str]]:
    return {(row["rule_id"], row["reason_code"]) for row in case["evaluation"]["rule_results"]}


def _observed(report: dict[str, Any]) -> set[tuple[str, str]]:
    return set().union(*(_observations(case) for case in report["cases"]))


def compare_coverage(policy: Policy, suite: Any, previous: Any, *,
                     min_distinct: int | None = None) -> dict[str, Any]:
    """Compare seen rule/reason pairs under one policy regardless of fixture identity."""
    current = suite_coverage(policy, suite, min_distinct=min_distinct)
    before = _observed(evaluate_suite(policy, previous))
    after = {(row["rule_id"], reason) for row in current["rules"] for reason in row["reason_counts"]}

    def ordered(pairs: set[tuple[str, str]]) -> list[dict[str, str]]:
        return [{"rule_id": rule, "reason_code": code} for rule, code in sorted(pairs)]

    return {**current, "lost_reasons": ordered(before - after), "gained_reasons": ordered(after - before)}


def _diversity_repair(current: dict[str, Any], prior: dict[str, Any], after: dict[str, Any],
                      before: dict[str, Any], minimum: int) -> list[int]:
    """Select prior cases with new response identities, capping goals at baseline coverage."""
    ids = _response_ids({"cases": current["cases"] + prior["cases"]}, minimum)
    split = len(current["cases"])
    occupied = {case["case_id"] for case in current["cases"]}
    seen: dict[tuple[str, str], set[int]] = {}
    original: dict[tuple[str, str], set[int]] = {}
    available = {}
    for index, case in enumerate(after["cases"]):
        for pair in _observations(case):
            seen.setdefault(pair, set()).add(ids[index])
    for index, case in enumerate(before["cases"]):
        pairs = _observations(case)
        for pair in pairs:
            original.setdefault(pair, set()).add(ids[split + index])
        if case["case_id"] not in occupied:
            available[index] = pairs
    goal = {pair: min(minimum, len(values)) for pair, values in original.items()}
    needed = {pair for pair in goal if len(seen.setdefault(pair, set())) < goal[pair]}
    selected = []
    while needed:
        def gain(i: int) -> int:
            return sum(ids[split + i] not in seen[pair] for pair in available[i] & needed)

        index = max(available, key=gain, default=None)
        if index is None or not gain(index):
            raise WorkflowInputError("Distinct coverage needs prior case IDs already in use.")
        for pair in available.pop(index) & needed:
            seen[pair].add(ids[split + index])
            if len(seen[pair]) == goal[pair]:
                needed.remove(pair)
        selected.append(index)
    return sorted(selected)


def restore_coverage(policy: Policy, suite: Any, previous: Any, *,
                     restore_distinct: int | None = None) -> dict[str, Any]:
    """Append original cases without overwriting current IDs or changing expectations."""
    current, prior = validate_suite(suite), validate_suite(previous)
    if current["suite_version"] != prior["suite_version"]:
        raise WorkflowInputError("Coverage restoration requires matching suite versions.")
    after, before = evaluate_suite(policy, current), evaluate_suite(policy, prior)
    if not (after["matches_expectations"] and before["matches_expectations"]):
        raise WorkflowInputError("Coverage restoration requires matching expectations in both suites.")
    if restore_distinct is not None:
        chosen = _diversity_repair(current, prior, after, before, restore_distinct)
        current["cases"].extend(prior["cases"][i] for i in chosen)
        return bounded_artifact(validate_suite(current))
    missing = _observed(before) - _observed(after)
    occupied = {case["case_id"] for case in current["cases"]}
    available = {i: _observations(case) for i, case in enumerate(before["cases"])
                 if case["case_id"] not in occupied}
    selected = []
    while missing:
        # Stable source order breaks ties. A selected case cannot cover a second missing pair later.
        index = max(available, key=lambda i: len(available[i] & missing), default=None)
        if index is None or not (available[index] & missing):
            raise WorkflowInputError("Lost reasons require a case ID already in use.")
        missing -= available.pop(index)
        selected.append(index)
    current["cases"].extend(prior["cases"][i] for i in sorted(selected))
    return bounded_artifact(validate_suite(current))
