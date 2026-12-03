"""Verify a recipient's individual native profile files against a separately held manifest."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
import json
from typing import Any

from . import campaign, joint, profiles
from .common import TestbenchError, canonical_json
from .receipt import _digest
from .workflow import bounded_artifact


def manifest(roster: Any, delivery: Any, catalog: Any, request: Any, plan: Any) -> dict:
    accepted = profiles._accepted(roster, delivery, catalog, request, plan)
    groups = {}
    for name, consumers in accepted["profiles"].items():
        parts = profiles._components(roster, delivery, catalog, consumers, name)
        groups[name] = {
            "consumers": consumers,
            "components": {key: _digest(value) for key, value in parts.items()},
        }
    return bounded_artifact({"handoff_version": "1.0", "plan_digest": _digest(accepted), "profiles": groups})


def _groups(expected: Any) -> dict:
    campaign._keys(bounded_artifact(expected), "handoff_version", "plan_digest", "profiles")
    groups = expected["profiles"]
    campaign._need(
        expected["handoff_version"] == "1.0"
        and campaign._hex(expected["plan_digest"])
        and isinstance(groups, dict)
        and 1 <= len(groups) <= profiles.MAX_POLICIES,
        "Invalid handoff manifest.",
    )
    consumers = []
    for name, group in groups.items():
        campaign._identifier(name)
        campaign._keys(group, "consumers", "components")
        campaign._keys(group["components"], *profiles.COMPONENTS)
        names = group["consumers"]
        campaign._need(
            isinstance(names, list)
            and bool(names)
            and all(isinstance(n, str) for n in names)
            and names == sorted(set(names))
            and all(campaign._hex(d) for d in group["components"].values()),
            "Invalid profile members or component fingerprints.",
        )
        consumers.extend(names)
    joint.validate_names(consumers)
    return groups


def _result(expected: dict, observed: dict, replay: dict) -> dict:
    groups = expected["profiles"]
    campaign._keys(observed, *groups)
    campaign._keys(replay, *groups)
    needed = []
    for name, group in sorted(groups.items()):
        campaign._keys(observed[name], *profiles.COMPONENTS)
        complete = True
        for component in profiles.COMPONENTS:
            actual = observed[name][component]
            campaign._need(
                actual in ("missing", "unreadable") or campaign._hex(actual), "Invalid component observation."
            )
            wanted = group["components"][component]
            if actual != wanted:
                complete = False
                needed.append(
                    {
                        "profile": name,
                        "component": component,
                        "reason": actual if actual in ("missing", "unreadable") else "mismatch",
                    }
                )
        campaign._need(
            (type(replay[name]) is bool if complete else replay[name] is None),
            "Native replay status is inconsistent with component observations.",
        )
    return bounded_artifact(
        {
            "handoff_audit_version": "1.0",
            "manifest_digest": _digest(expected),
            "observed": observed,
            "native_replay": replay,
            "needed": needed,
            "ready": all(value is True for value in replay.values()),
        }
    )


def audit(expected: Any, items: list, load: Callable[[Any], Any]) -> dict:
    groups = _groups(expected)
    campaign._need(len(items) <= 4 * len(groups), "Unexpected or repeated handoff component.")
    sources = {}
    for name, component, source in items:
        slot = (name, component)
        campaign._need(
            name in groups and component in profiles.COMPONENTS and slot not in sources,
            "Unexpected or repeated handoff component.",
        )
        sources[slot] = source
    observed, replay = {}, {}
    for name, group in sorted(groups.items()):
        fields = {}
        parts = {}
        for component in profiles.COMPONENTS:
            slot = (name, component)
            if slot not in sources:
                fields[component] = "missing"
                continue
            try:
                value = bounded_artifact(load(sources[slot]))
                fields[component] = _digest(value)
            except TestbenchError:
                fields[component] = "unreadable"
                continue
            if fields[component] == group["components"][component]:
                parts[component] = value
        observed[name] = fields
        replay[name] = None
        if len(parts) == len(profiles.COMPONENTS):
            try:
                checked = joint.verify(
                    parts["roster"], parts["delivery"], parts["policy"], parts["qualification"]
                )
                replay[name] = (
                    checked["verified"]
                    and checked["recomputed_decision"] == "qualified"
                    and sorted(parts["roster"]["pins"]) == group["consumers"]
                )
            except TestbenchError:
                replay[name] = False
    return _result(expected, observed, replay)


def redeliver(
    roster: Any, delivery: Any, catalog: Any, request: Any, plan: Any, report: Any, name: str, component: str
) -> dict:
    expected = manifest(roster, delivery, catalog, request, plan)
    campaign._keys(
        bounded_artifact(report),
        "handoff_audit_version",
        "manifest_digest",
        "observed",
        "native_replay",
        "needed",
        "ready",
    )
    recomputed = _result(expected, report["observed"], report["native_replay"])
    campaign._need(
        canonical_json(recomputed) == canonical_json(report),
        "Recipient audit is inconsistent with this handoff.",
    )
    campaign._need(
        any(r["profile"] == name and r["component"] == component for r in report["needed"]),
        "Select a missing, unreadable or mismatched component from this handoff.",
    )
    parts = profiles._components(roster, delivery, catalog, expected["profiles"][name]["consumers"], name)
    return deepcopy(parts[component])


MAX_BACKUP_COPIES = 128


def _inventory(copies: list, wanted: set, load: Callable[[Any], Any]) -> tuple[dict, dict, dict]:
    """Keep one bounded canonical snapshot per matching digest. Read every supplied file once."""
    campaign._need(len(copies) <= MAX_BACKUP_COPIES, "A recovery inventory allows at most 128 copies.")
    sources = {}
    for label, source in copies:
        campaign._identifier(label)
        campaign._need(label not in sources, "Backup copy identifiers must be unique.")
        sources[label] = source

    snapshots, selected, observations = {}, {}, {}
    for label, source in sorted(sources.items()):
        try:
            value = bounded_artifact(load(source))
            digest = _digest(value)
        except TestbenchError:
            observations[label] = "unreadable"
            continue
        if digest not in wanted:
            observations[label] = "unmatched"
            continue
        observations[label] = digest
        if digest not in snapshots:
            snapshots[digest] = canonical_json(value).encode("utf-8")
            selected[digest] = label
    return snapshots, selected, observations


def locate(expected: Any, copies: list, load: Callable[[Any], Any]) -> dict:
    groups = _groups(expected)
    wanted = {digest for group in groups.values() for digest in group["components"].values()}
    snapshots, selected, observations = _inventory(copies, wanted, load)
    locations, items = {}, []
    for name, group in sorted(groups.items()):
        locations[name] = {}
        for key, digest in group["components"].items():
            locations[name][key] = selected.get(digest)
            if digest in snapshots:
                items.append((name, key, digest))
    report = audit(expected, items, lambda digest: json.loads(snapshots[digest]))
    return bounded_artifact({
        "handoff_inventory_version": "1.0",
        "copies": observations,
        "locations": locations,
        "audit": report,
        "ready": report["ready"],
    })


def recover(expected: Any, copies: list, load: Callable[[Any], Any], name: str, component: str) -> Any:
    groups = _groups(expected)
    campaign._need(name in groups and component in profiles.COMPONENTS, "Unknown recovery slot.")
    digest = groups[name]["components"][component]
    snapshots, _, _ = _inventory(copies, {digest}, load)
    campaign._need(digest in snapshots, "No backup copy matches the selected manifest slot.")
    return json.loads(snapshots[digest])
