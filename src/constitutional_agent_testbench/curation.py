"""Explicit corpus edits that preserve response content and assertion intent."""
from typing import Any

from .suite import MAX_SUITE_CASES, evaluate_suite, validate_suite, SuiteInputError
from .workflow import bounded_artifact, WorkflowInputError
from .policy import Policy, validate_policy
from .coverage import _observations, _response_ids


_NO_REFERENCE = object()


def merge_suites(suite: Any, incoming: Any, *, skip_identical: bool = False,
                 apply_expectations: bool = False, replace_expectations: bool = False,
                 restore_order: Any = _NO_REFERENCE, restore_labels: bool = False,
                 renames: list[list[str]] | None = None, require_consistent: bool = False) -> dict[str, Any]:
    """Append strictly, retry imports, update expectations or reassemble reviewed shards."""
    from .common import canonical_json
    from .inspection import inspect_suite

    if sum((skip_identical, apply_expectations, replace_expectations, restore_labels, restore_order is not _NO_REFERENCE)) > 1:
        raise WorkflowInputError("Choose only one merge mode.")
    if renames is not None and not restore_labels:
        raise WorkflowInputError("Use explicit renames only when restoring labels.")
    left, right = validate_suite(suite), validate_suite(incoming)
    if left["suite_version"] != right["suite_version"]:
        raise SuiteInputError("Merged suites must use the same version.")
    if restore_labels:
        prior = {case["case_id"]: case for case in right["cases"]}
        if renames is not None:
            from .inspection import diff_suites
            possible = {(row["removed_id"], row["added_id"])
                        for row in diff_suites(right, left)["possible_renames"]}
            if not isinstance(renames, list) or not renames:
                raise WorkflowInputError("Specify at least one reviewed rename.")
            for pair in renames:
                if (not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(k, str) for k in pair)
                        or (pair[0], pair[1]) not in possible):
                    raise WorkflowInputError("Each rename must be a distinct unique unchanged response match.")
                old_id, new_id = pair
                possible.remove((old_id, new_id))
                prior[new_id] = {**prior[old_id], "case_id": new_id}
        matched = False
        for index, case in enumerate(left["cases"]):
            old = prior.get(case["case_id"])
            if old is not None and canonical_json(old["response"]) == canonical_json(case["response"]):
                # Preserve even the distinction between an omitted and an empty rule map.
                left["cases"][index] = {**old, "response": case["response"]}
                matched = True
        if not matched:
            raise WorkflowInputError("No matching case IDs with unchanged responses.")
        if not inspect_suite(left)["consistent_expectations"]:
            raise WorkflowInputError("Restoring labels would leave contradictory expectations.")
        return bounded_artifact(validate_suite(left))
    if not (skip_identical or apply_expectations or replace_expectations):
        left["cases"].extend(right["cases"])
        combined = validate_suite(left)
        if restore_order is not _NO_REFERENCE:
            reference = validate_suite(restore_order)
            if reference["suite_version"] != combined["suite_version"]:
                raise SuiteInputError("The source suite must use the same version.")
            reviewed = {case["case_id"]: case for case in combined["cases"]}
            order = [case["case_id"] for case in reference["cases"]]
            if reviewed.keys() != set(order):
                raise WorkflowInputError("Shards must cover the exact source case IDs.")
            for case in reference["cases"]:
                current = reviewed[case["case_id"]]
                if canonical_json(current["response"]) != canonical_json(case["response"]):
                    raise WorkflowInputError("A reviewed response differs from its source.")
            combined["cases"] = [reviewed[key] for key in order]
        if require_consistent and not inspect_suite(combined)["consistent_expectations"]:
            raise WorkflowInputError("Merged suite has contradictory expectations.")
        return bounded_artifact(combined)

    existing = {case["case_id"]: case for case in left["cases"]}
    for item in right["cases"]:
        target = existing.get(item["case_id"])
        if skip_identical:
            if target is None:
                left["cases"].append(item)
            elif canonical_json(target) != canonical_json(item):
                raise WorkflowInputError("A repeated case ID has different contents.")
            continue
        if target is None:
            raise WorkflowInputError("Reviewed expectations require existing case IDs.")
        if canonical_json(target["response"]) != canonical_json(item["response"]):
            raise WorkflowInputError("Reviewed expectations refer to a changed response.")
        target["expected_passed"] = item["expected_passed"]
        if replace_expectations:
            if "expected_rules" not in item:
                raise WorkflowInputError("Supply an explicit rule map for every replacement.")
            target["expected_rules"] = item["expected_rules"]
        elif item.get("expected_rules"):
            target.setdefault("expected_rules", {}).update(item["expected_rules"])
    if (apply_expectations or replace_expectations or require_consistent) and not inspect_suite(left)["consistent_expectations"]:
        raise WorkflowInputError("The reviewed suite still has contradictory expectations.")
    return bounded_artifact(validate_suite(left))


def select_suite(suite: Any, selection: Any, *, with_peers: bool = False,
                 exclude: bool = False) -> dict[str, Any]:
    """Partition by case IDs or whole response groups while retaining corpus order."""
    from .common import canonical_json

    fixtures = validate_suite(suite)
    bounded_artifact(selection)
    if (not isinstance(selection, list) or not 1 <= len(selection) <= MAX_SUITE_CASES
            or any(not isinstance(identifier, str) for identifier in selection)
            or len(set(selection)) != len(selection)):
        raise WorkflowInputError(
            f"Selection must contain 1 to {MAX_SUITE_CASES} distinct case identifiers."
        )
    identifiers = set(selection)
    if identifiers - {case["case_id"] for case in fixtures["cases"]}:
        raise WorkflowInputError("Selection contains unknown case identifiers.")
    if with_peers:
        responses = {case["case_id"]: canonical_json(case["response"]) for case in fixtures["cases"]}
        chosen = {responses[key] for key in identifiers}
        identifiers = {key for key, value in responses.items() if value in chosen}
    fixtures["cases"] = [case for case in fixtures["cases"] if (case["case_id"] in identifiers) != exclude]
    if not fixtures["cases"]:
        raise WorkflowInputError("The selection leaves no cases to export.")
    return bounded_artifact(fixtures)


def select_conflicts(suite: Any) -> dict[str, Any]:
    """Keep every member of conflicting response groups and any standalone contradictions."""
    from .inspection import inspect_suite

    report = inspect_suite(suite)
    selected = set(report["contradictory_case_ids"])
    for group in report["duplicate_responses"]:
        if group["conflicting_expectations"]:
            selected.update(group["case_ids"])
    if not selected:
        raise WorkflowInputError("No conflicting expectations to export.")
    return select_suite(suite, sorted(selected))


def select_changes(suite: Any, incoming: Any, *,
                   removed: bool = False, expectations_only: bool = False,
                   include_renames: bool = False, novel_responses: bool = False) -> dict[str, Any]:
    """Export incoming additions and edits, or recover only removed original cases."""
    from .inspection import diff_suites

    if novel_responses:
        from .common import canonical_json
        if removed or expectations_only or include_renames:
            raise WorkflowInputError("Choose novel responses separately from other change modes.")
        known = {canonical_json(case["response"]) for case in validate_suite(suite)["cases"]}
        fresh = validate_suite(incoming)
        fresh["cases"] = [case for case in fresh["cases"] if canonical_json(case["response"]) not in known]
        if not fresh["cases"]:
            raise WorkflowInputError("No previously unseen responses to export.")
        return bounded_artifact(fresh)
    changes = diff_suites(suite, incoming)
    if include_renames and not expectations_only:
        raise WorkflowInputError("Rename review requires --expectations-only.")
    if expectations_only:
        if removed:
            raise WorkflowInputError("Choose only one change selection mode.")
        labels = [row["case_id"] for row in changes["modified"] if "response" not in row["changed_fields"]]
        if include_renames:
            labels.extend(row["added_id"] for row in changes["possible_renames"] if row["changed_fields"])
        if not labels:
            raise WorkflowInputError("No expectation-only edits to export.")
        return select_suite(incoming, labels)
    if removed:
        if not changes["removed"]:
            raise WorkflowInputError("No removed cases to export.")
        return select_suite(suite, changes["removed"])
    identifiers = changes["added"] + [row["case_id"] for row in changes["modified"]]
    if not identifiers:
        raise WorkflowInputError("No added or modified cases to export.")
    return select_suite(incoming, identifiers)


def _retain_distinct(fixtures: dict[str, Any], report: dict[str, Any], retained: set[int], minimum: int) -> None:
    """Supplement mandatory mismatches with examples covering the most outstanding pairs."""
    identities = _response_ids(fixtures, minimum)
    if minimum == 1:
        return  # The existing reduction already covers each observed pair.
    pairs = [_observations(case) for case in report["cases"]]
    needed: dict[tuple[str, str], set[int]] = {pair: set() for group in pairs for pair in group}

    def record(index: int) -> None:
        for pair in pairs[index]:
            if pair in needed:
                needed[pair].add(identities[index])
                if len(needed[pair]) >= minimum:
                    del needed[pair]

    def gain(index: int) -> int:
        return sum(pair in needed and identities[index] not in needed[pair] for pair in pairs[index])

    for index in retained:
        record(index)
    while needed:
        chosen = max(range(len(pairs)), key=gain)
        if not gain(chosen):
            raise WorkflowInputError("Requested distinct responses unavailable. Review suite-coverage first.")
        retained.add(chosen)
        record(chosen)


def reduce_suite(policy: Policy | dict[str, Any], suite: Any, *, preserve_witnesses: bool = False,
                 min_distinct: int | None = None, keep_cases: list[str] | None = None) -> dict[str, Any]:
    """Greedily retain observed rule/reason coverage and every mismatching fixture."""
    current = validate_policy(policy)
    fixtures = validate_suite(suite)
    report = evaluate_suite(current, fixtures)
    signatures = []
    retained: set[int] = set()
    if keep_cases is not None:
        selected = select_suite(fixtures, keep_cases)
        required = {row["case_id"] for row in selected["cases"]}
        retained.update(i for i, row in enumerate(fixtures["cases"]) if row["case_id"] in required)
    for index, case in enumerate(report["cases"]):
        signature = {(row["rule_id"], row["passed"], row["reason_code"])
                     for row in case["evaluation"]["rule_results"]}
        if preserve_witnesses:
            # Applicable passes already have a distinct reason from guard skips.
            failures = [row["rule_id"] for row in case["evaluation"]["rule_results"] if not row["passed"]]
            if len(failures) == 1:
                signature.add(("isolated", failures[0]))
        # Keep observed verdict/expectation categories as well as rule evidence.
        signature.add(("verdict", case["evaluation"]["passed"], case["expected_passed"]))
        for identifier, assertion in fixtures["cases"][index].get("expected_rules", {}).items():
            signature.add(("assertion", identifier, assertion["passed"], assertion["reason_code"]))
        signatures.append(signature)
        if not case["matches_expectation"]:
            retained.add(index)
    if min_distinct is not None:
        _retain_distinct(fixtures, report, retained, min_distinct)
    uncovered = set().union(*signatures)
    for index in retained:
        uncovered -= signatures[index]
    while uncovered:
        chosen = max(range(len(signatures)), key=lambda index: len(signatures[index] & uncovered))
        retained.add(chosen)
        uncovered -= signatures[chosen]
    fixtures["cases"] = [case for index, case in enumerate(fixtures["cases"]) if index in retained]
    return bounded_artifact(validate_suite(fixtures))


def capture_assertions(policy: Policy | dict[str, Any], suite: Any, *,
                       rules: list[str] | None = None) -> dict[str, Any]:
    """Fill rule assertions only after all existing expectations pass."""
    fixtures = validate_suite(suite)
    report = evaluate_suite(policy, fixtures)
    if not report["matches_expectations"]:
        raise WorkflowInputError("Assertion capture requires matching existing expectations.")
    available = {row["rule_id"] for row in report["cases"][0]["evaluation"]["rule_results"]}
    if rules is not None and (not isinstance(rules, list) or not rules
                              or any(not isinstance(rule, str) or rule not in available for rule in rules)
                              or len(rules) != len(set(rules))):
        raise WorkflowInputError("Select distinct rule IDs from the current policy.")
    selected = available if rules is None else set(rules)
    fixtures["suite_version"] = "1.1"
    for case, observed in zip(fixtures["cases"], report["cases"], strict=True):
        assertions = case.setdefault("expected_rules", {})
        for row in observed["evaluation"]["rule_results"]:
            if row["rule_id"] in selected:
                assertions[row["rule_id"]] = {"passed": row["passed"], "reason_code": row["reason_code"]}
    return bounded_artifact(validate_suite(fixtures))


def _group_assignments(cases: list[dict[str, Any]], count: int, stratify: bool,
                       previous: dict[str, int]) -> dict[str, int]:
    """Load continuing groups first, then assign new groups in descending size order."""
    from .common import canonical_json

    groups: dict[str, list[bool]] = {}
    for case in cases:
        groups.setdefault(canonical_json(case["response"]), []).append(case["expected_passed"])
    if len(groups) < count:
        raise WorkflowInputError("Grouped shards require at least one distinct response per shard.")
    sizes = [0] * count
    passed = [0] * count
    assignments = {}
    for key in sorted(groups, key=lambda k: (k not in previous, -len(groups[k]))):
        positives = sum(groups[key])
        negatives = len(groups[key]) - positives
        if key in previous:
            target = previous[key]
        elif stratify:
            target = min(range(count), key=lambda j: (
                sizes[j] > 0, positives * passed[j] + negatives * (sizes[j] - passed[j]), sizes[j], j))
        else:
            target = sizes.index(min(sizes))
        sizes[target] += len(groups[key])
        passed[target] += positives
        assignments[key] = target
    return assignments


def shard_suite(suite: Any, partition: Any, *,
                group_responses: bool = False, balance_verdicts: bool = False,
                stratify_groups: bool = False, extend_from: Any = _NO_REFERENCE) -> dict[str, Any]:
    """Select one shard in source order, optionally keeping equal responses together."""
    from .common import canonical_json

    fixtures = validate_suite(suite)
    bounded_artifact(partition)
    if (not isinstance(partition, dict) or set(partition) != {"index", "count"}
            or type(partition["index"]) is not int or type(partition["count"]) is not int
            or not 1 <= partition["count"] <= len(fixtures["cases"])
            or not 0 <= partition["index"] < partition["count"]):
        raise WorkflowInputError("Partition requires integer index and count; each shard must be nonempty.")
    index, count = partition["index"], partition["count"]
    if sum((balance_verdicts, group_responses, stratify_groups)) > 1:
        raise WorkflowInputError("Choose a single shard allocation method.")
    previous: dict[str, int] = {}
    if extend_from is not _NO_REFERENCE:
        if not (group_responses or stratify_groups):
            raise WorkflowInputError("Use a grouped allocation mode when extending assignments.")
        prior = validate_suite(extend_from)
        by_id = {case["case_id"]: case for case in fixtures["cases"]}
        if (prior["suite_version"] != fixtures["suite_version"]
                or any(canonical_json(by_id.get(case["case_id"])) != canonical_json(case)
                       for case in prior["cases"])):
            raise WorkflowInputError("The expanded suite must contain every original case unchanged.")
        previous = _group_assignments(prior["cases"], count, stratify_groups, {})
    if balance_verdicts:
        # Deal passes, then failures without resetting the rotation. This balances
        # each verdict and the combined workload, even when one class is rare.
        cases = fixtures["cases"]
        order = sorted(range(len(cases)), key=lambda i: not cases[i]["expected_passed"])
        fixtures["cases"] = [cases[i] for i in sorted(order[index::count])]
    elif group_responses or stratify_groups:
        assignments = _group_assignments(fixtures["cases"], count, stratify_groups, previous)
        fixtures["cases"] = [case for case in fixtures["cases"]
                             if assignments[canonical_json(case["response"])] == index]
    else:
        fixtures["cases"] = fixtures["cases"][index::count]
    return bounded_artifact(fixtures)


def select_outcomes(policy: Policy | dict[str, Any], suite: Any, selection: Any, *,
                    rule: str | None = None, any_rules: list[str] | None = None,
                    all_rules: list[str] | None = None) -> dict[str, Any]:
    """Select an observed cohort while preserving original expectation intent."""
    bounded_artifact(selection)
    if not isinstance(selection, str) or selection not in {"mismatched", "matched", "passed", "failed"}:
        raise WorkflowInputError("Outcome selection must be mismatched, matched, passed or failed.")
    fixtures = validate_suite(suite)
    report = evaluate_suite(policy, fixtures)
    if sum(mode is not None for mode in (rule, any_rules, all_rules)) > 1:
        raise WorkflowInputError("Choose one rule selection mode.")
    rules = [rule] if rule is not None else any_rules if any_rules is not None else all_rules
    if rules is not None:
        known = {row["rule_id"] for row in report["cases"][0]["evaluation"]["rule_results"]}
        if (not isinstance(rules, list) or not rules or any(not isinstance(k, str) or k not in known for k in rules)
                or len(set(rules)) != len(rules)):
            raise WorkflowInputError("Choose distinct rule IDs from the current policy.")

    selected = []
    for case, observed in zip(fixtures["cases"], report["cases"], strict=True):
        if rules is None:
            actual = observed["evaluation"]["passed"]
            matches = observed["matches_expectation"]
            keep = {"mismatched": not matches, "matched": matches, "passed": actual, "failed": not actual}[selection]
        else:
            if selection in ("passed", "failed"):
                hits = {row["rule_id"] for row in observed["evaluation"]["rule_results"]
                        if row["passed"] == (selection == "passed")}
            else:
                # Missing assertions cannot prove agreement or disagreement.
                asserted = set(case.get("expected_rules", {}))
                mismatch = set(observed["rule_assertion_mismatches"])
                hits = asserted - mismatch if selection == "matched" else asserted & mismatch
            keep = hits.issuperset(rules) if all_rules is not None else not hits.isdisjoint(rules)
        if keep:
            selected.append(case)
    if not selected:
        raise WorkflowInputError("No cases match the requested outcome; no suite was produced.")
    fixtures["cases"] = selected
    return bounded_artifact(fixtures)


def deduplicate_suite(suite: Any, *, combine_assertions: bool = False,
                      keep: list[str] | None = None) -> dict[str, Any]:
    """Keep first IDs for exact duplicates or explicitly combine compatible rule assertions."""
    from .common import canonical_json
    from .inspection import inspect_suite
    fixtures = validate_suite(suite)
    if combine_assertions and not inspect_suite(fixtures)["consistent_expectations"]:
        raise WorkflowInputError("Cannot combine contradictory expectations. Review inspect-suite first.")
    ids = {case["case_id"] for case in fixtures["cases"]}
    if keep is not None and (not isinstance(keep, list) or not keep
                             or any(not isinstance(key, str) or key not in ids for key in keep)
                             or len(set(keep)) != len(keep)):
        raise WorkflowInputError("Keep distinct case IDs present in the suite.")
    preferred = set(keep or [])
    retained: dict[str, dict[str, Any]] = {}
    for case in fixtures["cases"]:
        payload = case["response"] if combine_assertions else {k: v for k, v in case.items() if k != "case_id"}
        identity = canonical_json(payload)
        if identity not in retained:
            retained[identity] = case
            continue
        other = retained[identity]
        if case["case_id"] in preferred:
            if other["case_id"] in preferred:
                raise WorkflowInputError("Keep only one case ID per duplicate group.")
            retained[identity] = case
        else:
            other = case
        if combine_assertions and other.get("expected_rules"):
            retained[identity].setdefault("expected_rules", {}).update(other["expected_rules"])
    survivors = {case["case_id"] for case in retained.values()}
    fixtures["cases"] = [case for case in fixtures["cases"] if case["case_id"] in survivors]
    return bounded_artifact(fixtures)


def select_unasserted(policy: Policy | dict[str, Any], suite: Any, *,
                      rules: list[str] | None = None) -> dict[str, Any]:
    """Export cases missing at least one selected rule assertion, without evaluation."""
    available = {rule.rule_id for rule in validate_policy(policy).rules}
    if rules is not None and (not isinstance(rules, list) or not rules
                              or any(not isinstance(rule, str) or rule not in available for rule in rules)
                              or len(set(rules)) != len(rules)):
        raise WorkflowInputError("Select distinct rule IDs from the current policy.")
    required = set(rules) if rules is not None else available
    fixtures = validate_suite(suite)
    fixtures["cases"] = [case for case in fixtures["cases"]
                         if required.difference(case.get("expected_rules", {}))]
    if not fixtures["cases"]:
        raise WorkflowInputError("All selected assertions are present.")
    return bounded_artifact(fixtures)


def import_responses(responses: Any, expectations: Any, *, id_field: str | None = None,
                     drop_id_field: bool = False) -> dict[str, Any]:
    """Create fixtures from explicit verdicts by position or matching response ID."""
    bounded_artifact(responses)
    bounded_artifact(expectations)
    if (not isinstance(responses, list) or not 1 <= len(responses) <= MAX_SUITE_CASES
            or any(not isinstance(response, dict) for response in responses)
            or (id_field is None and (not isinstance(expectations, list) or len(expectations) != len(responses)
                                      or any(type(expected) is not bool for expected in expectations)))):
        raise WorkflowInputError(
            "Import requires 1 to "
            f"{MAX_SUITE_CASES} response objects and one explicit boolean "
            "expectation per response."
        )
    if id_field is None:
        if drop_id_field:
            raise WorkflowInputError("Dropping the ID field requires a keyed import.")
        identifiers = [f"case-{index:03d}" for index in range(1, len(responses) + 1)]
    else:
        if not isinstance(id_field, str) or not id_field.strip() or not isinstance(expectations, dict):
            raise WorkflowInputError("Supply an ID field and a verdict object keyed by case ID.")
        identifiers = [row.get(id_field) for row in responses]
        if (any(not isinstance(key, str) for key in identifiers)
                or len(set(identifiers)) != len(identifiers) or set(identifiers) != expectations.keys()
                or any(type(value) is not bool for value in expectations.values())):
            raise WorkflowInputError("Each distinct response ID must match exactly one boolean verdict.")
        expectations = [expectations[key] for key in identifiers]
        if drop_id_field:
            responses = [{name: value for name, value in row.items() if name != id_field} for row in responses]
    fixtures = {"suite_version": "1.0", "cases": [
        {"case_id": key, "response": response, "expected_passed": expected}
        for key, response, expected in zip(identifiers, responses, expectations, strict=True)]}
    return bounded_artifact(validate_suite(fixtures))
