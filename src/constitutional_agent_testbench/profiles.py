"""Offline placement of an unchanged consumer roster across explicitly allowed policies."""

from __future__ import annotations

from copy import deepcopy
from itertools import combinations
from typing import Any

from . import campaign, joint, qualification
from .common import canonical_json
from .evaluator import _compile, _evaluate_compiled
from .policy import policy_to_dict, validate_policy
from .receipt import _digest
from .workflow import bounded_artifact

MAX_POLICIES = 16
COMPONENTS = ("policy", "roster", "delivery", "qualification")


def _policies(catalog: Any) -> dict:
    campaign._keys(bounded_artifact(catalog), "catalog_version", "policies")
    members = catalog["policies"]
    campaign._need(
        catalog["catalog_version"] == "1.0"
        and isinstance(members, dict)
        and 1 <= len(members) <= MAX_POLICIES,
        "Expected a catalog of 1 to 16 named policies.",
    )
    parsed = {}
    fingerprints = set()
    for name, value in sorted(members.items()):
        campaign._identifier(name)
        policy = validate_policy(value)
        mark = _digest(policy_to_dict(policy))
        campaign._need(mark not in fingerprints, "Duplicate normalized policy under another profile name.")
        fingerprints.add(mark)
        parsed[name] = policy
    return parsed


def catalog(members: dict) -> dict:
    result = {"catalog_version": "1.0", "policies": members}
    _policies(result)
    return result


def _names(roster: Any) -> set:
    campaign._keys(bounded_artifact(roster), "roster_version", "pins")
    campaign._need(
        roster["roster_version"] == "1.0" and isinstance(roster["pins"], dict),
        "Expected a version 1.0 independent consumer roster.",
    )
    joint.validate_names(list(roster["pins"]))
    joint.assemble("joint-roster", roster["pins"])
    return set(roster["pins"])


def _limit(value: Any) -> None:
    campaign._need(type(value) is int and 1 <= value <= MAX_POLICIES, "Select a profile limit from 1 to 16.")


def request(roster: Any, choices: Any, placement: Any) -> dict:
    names = _names(roster)
    _policies(choices)
    campaign._keys(bounded_artifact(placement), "max_profiles", "together")
    _limit(placement["max_profiles"])
    groups = placement["together"]
    campaign._need(isinstance(groups, list), "Expected a list of co-location declarations.")
    units = [{name} for name in sorted(names)]
    for group in groups:
        campaign._need(
            isinstance(group, list)
            and 2 <= len(group) <= len(names)
            and all(isinstance(n, str) and n in names for n in group)
            and len(set(group)) == len(group),
            "Co-location must name distinct consumers from the retained roster.",
        )
        joined = set(group)
        untouched = []
        for unit in units:
            if joined.isdisjoint(unit):
                untouched.append(unit)
            else:
                joined.update(unit)
        units = [*untouched, joined]
    return {
        "placement_version": "1.0",
        "roster_digest": _digest(roster),
        "catalog_digest": _digest(choices),
        "max_profiles": placement["max_profiles"],
        "units": sorted(sorted(u) for u in units),
    }


def _validate_request(selection: Any, roster: dict, choices: dict) -> None:
    campaign._keys(
        bounded_artifact(selection),
        "placement_version",
        "roster_digest",
        "catalog_digest",
        "max_profiles",
        "units",
    )
    campaign._need(
        selection["placement_version"] == "1.0"
        and selection["roster_digest"] == _digest(roster)
        and selection["catalog_digest"] == _digest(choices),
        "Placement differs from its retained roster or catalog.",
    )
    _limit(selection["max_profiles"])
    units = selection["units"]
    names = set(roster["pins"])
    campaign._need(isinstance(units, list) and 1 <= len(units) <= len(names), "Invalid placement partition.")
    seen = set()
    for group in units:
        campaign._need(
            isinstance(group, list)
            and bool(group)
            and all(isinstance(n, str) and n in names for n in group)
            and group == sorted(set(group))
            and seen.isdisjoint(group),
            "Invalid or duplicated consumer in placement.",
        )
        seen.update(group)
    campaign._need(seen == names and units == sorted(units), "Placement must cover the entire pinned roster.")


def _minimum(groups: list, names: list) -> tuple:
    # At most 16 catalog entries. Increasing cardinality gives an exact minimum;
    # combinations over sorted profile names give the documented tie break.
    masks = {
        name: sum(1 << i for i, group in enumerate(groups) if name in group["eligible"]) for name in names
    }
    required = (1 << len(groups)) - 1
    for count in range(1, min(len(groups), len(names)) + 1):
        for selected in combinations(names, count):
            covered = 0
            for name in selected:
                covered |= masks[name]
            if covered == required:
                return selected
    return ()


def plan(roster: Any, delivery: Any, choices: Any, selection: Any) -> dict:
    pins, responses, cases = joint._selected(roster, delivery)
    policies = _policies(choices)
    _validate_request(selection, roster, choices)
    campaign._need(
        len(responses) * sum(len(p.rules) for p in policies.values()) <= campaign.MAX_RULE_CASES,
        "Catalog exceeds the 8192 unique response-rule evaluation budget.",
    )
    eligible = {name: [] for name in sorted(pins)}
    for name, policy in policies.items():
        compiled = _compile(policy)
        observed = {
            key: _evaluate_compiled(policy.policy_id, compiled, response)
            for key, response in responses.items()
        }
        matching = set(pins)
        for route, row in cases:
            consumer = route["consumer"]
            if (
                consumer in matching
                and not qualification._check_case(row, observed[route["response_digest"]])["qualifies"]
            ):
                matching.remove(consumer)
        for consumer in matching:
            eligible[consumer].append(name)
    units = [
        {"consumers": unit, "eligible": [p for p in policies if all(p in eligible[n] for n in unit)]}
        for unit in selection["units"]
    ]
    selected = _minimum(units, list(policies)) if all(g["eligible"] for g in units) else ()
    decision = "placeable" if selected else "uncovered_group"
    if selected and len(selected) > selection["max_profiles"]:
        decision = "profile_limit_exceeded"
    placements = {}
    if decision == "placeable":
        for group in units:
            name = next(p for p in selected if p in group["eligible"])
            placements.setdefault(name, []).extend(group["consumers"])
        placements = {name: sorted(placements[name]) for name in selected}
    return bounded_artifact(
        {
            "profile_plan_version": "1.0",
            "request_digest": _digest(selection),
            "policy_digests": {name: _digest(policy_to_dict(policy)) for name, policy in policies.items()},
            "delivery_digest": _digest(delivery),
            "decision": decision,
            "ready": decision == "placeable",
            "minimum_profiles": len(selected) if selected else None,
            "eligible_by_consumer": eligible,
            "groups": units,
            "profiles": placements,
        }
    )


def verify(roster: Any, delivery: Any, choices: Any, selection: Any, report: Any) -> dict:
    current = plan(roster, delivery, choices, selection)
    return {
        "verified": canonical_json(bounded_artifact(report)) == canonical_json(current),
        "recomputed_decision": current["decision"],
        "minimum_profiles": current["minimum_profiles"],
        "request_digest": current["request_digest"],
    }


def _accepted(roster: Any, delivery: Any, choices: Any, selection: Any, report: Any) -> dict:
    current = plan(roster, delivery, choices, selection)
    campaign._need(
        canonical_json(bounded_artifact(report)) == canonical_json(current),
        "Placement plan differs from replay.",
    )
    campaign._need(current["ready"], "A complete, qualifying placement is required.")
    return current


def _components(roster: dict, delivery: dict, choices: dict, members: list[str], name: str) -> dict:
    subset = {"roster_version": "1.0", "pins": {owner: roster["pins"][owner] for owner in members}}
    packs = {"delivery_version": "1.0", "packs": {owner: delivery["packs"][owner] for owner in members}}
    policy = choices["policies"][name]
    checked = joint.qualify(subset, packs, policy)
    campaign._need(checked["qualifies"], "Exported profile must pass native joint qualification.")
    return {"roster": subset, "delivery": packs, "policy": policy, "qualification": checked}


def export(
    roster: Any, delivery: Any, choices: Any, selection: Any, report: Any, name: str, component: str
) -> dict:
    current = _accepted(roster, delivery, choices, selection, report)
    campaign._need(
        name in current["profiles"] and component in COMPONENTS,
        "Select a component of a profile in a complete, qualifying placement.",
    )
    parts = _components(roster, delivery, choices, current["profiles"][name], name)
    return deepcopy(parts[component])
