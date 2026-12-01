"""Reconcile independent consumers' pinned obligations for a single shared policy."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from . import campaign, qualification
from .common import canonical_json
from .evaluator import _compile, _evaluate_compiled
from .policy import policy_to_dict, validate_policy
from .receipt import _digest
from .workflow import bounded_artifact

MAX_CONSUMERS = 16


def validate_names(names: list) -> None:
    campaign._need(1 <= len(names) <= MAX_CONSUMERS, "Select between one and sixteen named consumers.")
    for name in names:
        campaign._identifier(name)
    campaign._need(len(set(names)) == len(names), "A consumer name may only be selected once.")


def assemble(command: str, members: dict) -> dict:
    """Package explicitly supplied inputs; independent cross-validation happens on receipt."""
    if command == "joint-roster":
        for pin in members.values():
            campaign._keys(
                pin, "qualification_pin_version", "selection_digest", "terminal_contract", "pack_digest"
            )
            campaign._need(
                pin["qualification_pin_version"] == "1.0"
                and all(
                    campaign._hex(pin[k]) for k in ("selection_digest", "terminal_contract", "pack_digest")
                ),
                "Expected a version 1.0 qualification pin.",
            )
        return bounded_artifact({"roster_version": "1.0", "pins": members})
    for pack in members.values():
        campaign._keys(
            pack,
            "qualification_version",
            "selection_digest",
            "terminal_contract",
            "reference_policy",
            "cases",
        )
        qualification._validate(pack, qualification._pin(pack))
    return bounded_artifact({"delivery_version": "1.0", "packs": members})


def _selected(roster: Any, delivery: Any) -> tuple[dict, dict, list]:
    """Keep consumer selection independent of the incoming packs."""
    campaign._keys(bounded_artifact(roster), "roster_version", "pins")
    campaign._keys(bounded_artifact(delivery), "delivery_version", "packs")
    campaign._need(
        roster["roster_version"] == delivery["delivery_version"] == "1.0",
        "Unsupported joint roster or delivery version.",
    )
    pins, packs = roster["pins"], delivery["packs"]
    campaign._need(isinstance(pins, dict), "Expected a mapping of consumer names to independent pins.")
    validate_names(list(pins))
    campaign._need(
        isinstance(packs, dict) and packs.keys() == pins.keys(),
        "Delivery must supply exactly the consumers selected in the independent roster.",
    )
    responses = {}
    cases = []
    for consumer in sorted(pins):
        qualification._validate(packs[consumer], pins[consumer])
        ordered = sorted(packs[consumer]["cases"], key=lambda c: tuple(c[k] for k in qualification._ROUTE))
        for row in ordered:
            fingerprint = _digest(row["response"])
            responses.setdefault(fingerprint, row["response"])
            route = {
                "consumer": consumer,
                **{k: row[k] for k in qualification._ROUTE},
                "response_digest": fingerprint,
            }
            cases.append((route, row))
    return pins, responses, cases


def _conflicts(cases: list) -> list:
    # Every declared rule produces a reason on every response, even when its guard skips.
    # An absent rule (None) is therefore a policy-wide constraint.
    demands: dict = defaultdict(lambda: defaultdict(list))
    for route, row in cases:
        response = route["response_digest"]
        demands[("verdict", response, "")][row["expected_passed"]].append(route)
        for rule, reason in row["expected_reasons"].items():
            demands[("rule_reason", response, rule)][reason].append(route)
            demands[("rule_presence", "", rule)][reason is not None].append(route)

    conflicts = []
    for (kind, response, rule), requirements in sorted(demands.items()):
        if len(requirements) > 1:
            entry = {
                "kind": kind,
                "alternatives": [
                    {"requires": value, "routes": routes}
                    for value, routes in sorted(
                        requirements.items(), key=lambda item: canonical_json(item[0])
                    )
                ],
            }
            if response:
                entry["response_digest"] = response
            if rule:
                entry["rule_id"] = rule
            conflicts.append(entry)
    return conflicts


def _review(roster: dict, pins: dict, responses: dict, cases: list) -> dict:
    conflicts = _conflicts(cases)
    return {
        "joint_review_version": "1.0",
        "roster_digest": _digest(roster),
        "consumer_packs": {name: pins[name]["pack_digest"] for name in sorted(pins)},
        "routed_cases": len(cases),
        "unique_responses": len(responses),
        "directly_consistent": not conflicts,
        "conflicts": conflicts,
    }


def reconcile(roster: Any, delivery: Any) -> dict:
    """Locate contradictory verdict, selected reason and rule-presence requirements."""
    pins, responses, cases = _selected(roster, delivery)
    return bounded_artifact(_review(roster, pins, responses, cases))


def qualify(roster: Any, delivery: Any, policy: Any) -> dict:
    pins, responses, cases = _selected(roster, delivery)
    candidate = validate_policy(policy)
    campaign._need(
        len(responses) * len(candidate.rules) <= campaign.MAX_RULE_CASES,
        "Joint qualification exceeds the unique response-rule budget.",
    )
    compiled = _compile(candidate)
    observed = {
        key: _evaluate_compiled(candidate.policy_id, compiled, response)
        for key, response in responses.items()
    }
    review = _review(roster, pins, responses, cases)
    results = {name: {"selected_cases": 0, "matching_cases": 0, "mismatches": []} for name in sorted(pins)}
    for route, row in cases:
        owner = results[route["consumer"]]
        owner["selected_cases"] += 1
        case = qualification._check_case(row, observed[route["response_digest"]])
        if case["qualifies"]:
            owner["matching_cases"] += 1
        else:
            owner["mismatches"].append({"response_digest": route["response_digest"], **case})
    matches = all(not owner["mismatches"] for owner in results.values())
    if not review["directly_consistent"]:
        decision = "conflicting_obligations"
    elif not matches:
        decision = "candidate_mismatch"
    else:
        decision = "qualified"
    return bounded_artifact(
        {
            "joint_qualification_version": "1.0",
            "candidate_policy": _digest(policy_to_dict(candidate)),
            "decision": decision,
            "qualifies": decision == "qualified",
            "review": review,
            "consumers": results,
        }
    )


def verify(roster: Any, delivery: Any, policy: Any, report: Any) -> dict:
    result = qualify(roster, delivery, policy)
    return {
        "verified": canonical_json(result) == canonical_json(bounded_artifact(report)),
        "recomputed_decision": result["decision"],
        "roster_digest": result["review"]["roster_digest"],
        "candidate_policy": result["candidate_policy"],
    }
