"""Compare two pinned policy migrations and recover distinguishing fixtures."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from . import campaign, impact
from .common import canonical_json
from .receipt import _digest
from .workflow import bounded_artifact


def _pinned(pin: Any, checkpoint: Any) -> dict:
    campaign._validate(pin, frozen=True)
    campaign._validate(checkpoint, frozen=True)
    campaign._need(pin["plan_digest"] == checkpoint["plan_digest"], "Checkpoint differs from its frozen revision.")
    campaign._need(set(checkpoint["runs"]) == set(pin["plan"]["cohorts"]), "Run every cohort before revision review.")
    campaign._queue(checkpoint)
    return pin["plan"]


def _cell(pair: dict, corpus: dict, index: dict | None = None) -> dict:
    cohorts = corpus["cohorts"]
    cases = sum(len(suite["cases"]) for suite in cohorts.values())
    rules = sum(len(pair[key]["rules"]) for key in ("baseline", "candidate"))
    campaign._need(cases * rules <= campaign.MAX_RULE_CASES, "Cross-revision cell exceeds the rule-case budget.")
    changes, _, _ = impact._measure(pair, cohorts, cohorts.keys(), index)
    return changes


def _contrast(a: int | None, b: int | None, c: int | None, d: int | None) -> str:
    if a is None:
        return "new_obligation"
    if d is None:
        return "retired_obligation"
    start, old_on_new, new_on_old, end = map(bool, (a, b, c, d))
    corpus_effect, policy_effect = old_on_new != start, new_on_old != start
    if start == end:
        return "offsetting" if corpus_effect or policy_effect else "stable"
    if corpus_effect and policy_effect:
        return "either_change"
    if corpus_effect:
        return "corpus_only"
    return "policy_only" if policy_effect else "combined"


def _scope(state: dict) -> dict:
    plan = state["plan"]
    return {"campaign_id": plan["campaign_id"], "plan_digest": state["plan_digest"],
            "checkpoint_digest": _digest(state), "baseline_digest": _digest(plan["baseline"]),
            "candidate_digest": _digest(plan["candidate"]),
            "cohorts": {key: {"case_count": len(suite["cases"]), "suite_digest": _digest(suite)}
                        for key, suite in sorted(plan["cohorts"].items())}}


def study(previous_pin: Any, previous: Any, current_pin: Any, current: Any) -> dict:
    old = _pinned(previous_pin, previous)
    new = _pinned(current_pin, current)
    cells = {"previous_on_previous": _cell(old, old), "previous_on_current": _cell(old, new),
             "current_on_previous": _cell(new, old), "current_on_current": _cell(new, new)}
    results = []
    lost = []
    gaps = []
    for key in sorted(cells["previous_on_previous"].keys() | cells["current_on_current"].keys()):
        counts = {label: (rows[key]["witness_count"] if key in rows else None) for label, rows in cells.items()}
        before, after = counts["previous_on_previous"], counts["current_on_current"]
        if before and after == 0:
            lost.append(key)
        if after == 0:
            gaps.append(key)
        examples = {label: (rows[key]["witnesses"][0] if key in rows and rows[key]["witnesses"] else None)
                    for label, rows in cells.items()}
        contrast = _contrast(before, counts["previous_on_current"], counts["current_on_previous"], after)
        results.append({"rule_id": key, "witness_counts": counts, "first_witness": examples, "contrast": contrast})
    return bounded_artifact({"revision_study_version": "1.0", "previous": _scope(previous), "current": _scope(current),
                             "rules": results, "lost_witnesses": lost, "current_gaps": gaps, "no_witness_loss": not lost})


def verify_study(previous_pin: Any, previous: Any, current_pin: Any, current: Any, report: Any) -> dict:
    replay = study(previous_pin, previous, current_pin, current)
    return {"verified": canonical_json(replay) == canonical_json(bounded_artifact(report)),
            "previous_digest": replay["previous"]["plan_digest"], "current_digest": replay["current"]["plan_digest"],
            "recomputed_no_witness_loss": replay["no_witness_loss"]}


def _recovery(previous_pin: Any, previous: Any, current_pin: Any, current: Any, request: Any) -> tuple[dict, dict | None]:
    source = _pinned(previous_pin, previous)
    target = _pinned(current_pin, current)
    campaign._keys(request, "rules", "cohort")
    name, rules = request["cohort"], request["rules"]
    campaign._identifier(name)
    campaign._need(name not in target["cohorts"], "Choose a new target cohort name.")
    campaign._need(isinstance(rules, list) and 1 <= len(rules) <= 32, "Select 1 to 32 rule IDs.")
    for key in rules:
        campaign._identifier(key)
    remaining = set(rules)
    gaps = {key for key, row in _cell(target, target).items() if not row["witness_count"]}
    campaign._need(len(rules) == len(remaining) and remaining <= gaps, "Select unique current definition gaps.")
    witnesses: dict = {}
    _cell(target, source, witnesses)
    cases = {(name, case["case_id"]): case for name, suite in source["cohorts"].items() for case in suite["cases"]}
    selected = []
    copied = []
    while remaining:
        choices = [(ref, hits & remaining) for ref, hits in witnesses.items() if hits & remaining]
        if not choices:
            break
        ref, covers = min(choices, key=lambda item: (-len(item[1]), item[0]))
        case = deepcopy(cases[ref])
        case_digest = _digest(case)
        case["case_id"] = "carry-" + _digest([previous["plan_digest"], *ref, case_digest])
        selected.append({"source_cohort": ref[0], "source_case": ref[1], "source_case_digest": case_digest,
                         "target_case": case["case_id"], "covers": sorted(covers)})
        copied.append(case)
        remaining -= covers
    expanded = None
    if not remaining:
        expanded = impact.extend_campaign(current, name, {"suite_version": "1.1", "cases": copied})
    proposal = bounded_artifact({"recovery_version": "1.0", "previous_plan": previous["plan_digest"],
                                 "current_plan": current["plan_digest"], "current_checkpoint": _digest(current),
                                 "request": {"cohort": name, "rules": sorted(rules)}, "selection": selected,
                                 "unrecoverable": sorted(remaining), "ready": expanded is not None,
                                 "proposed_plan": expanded["plan_digest"] if expanded else None})
    return proposal, expanded


def plan_recovery(previous_pin: Any, previous: Any, current_pin: Any, current: Any, request: Any) -> dict:
    return _recovery(previous_pin, previous, current_pin, current, request)[0]


def apply_recovery(previous_pin: Any, previous: Any, current_pin: Any, current: Any, proposal: Any) -> dict:
    bounded_artifact(proposal)
    campaign._need(isinstance(proposal, dict) and "request" in proposal, "Expected a recovery proposal.")
    expected, expanded = _recovery(previous_pin, previous, current_pin, current, proposal["request"])
    campaign._need(canonical_json(expected) == canonical_json(proposal), "Recovery proposal differs from replay.")
    campaign._need(expanded is not None, "The prior corpus lacks witnesses for the complete request.")
    return expanded
