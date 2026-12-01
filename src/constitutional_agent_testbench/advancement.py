"""Advance selected consumers along reviewed native lineages and rebuild a joint delivery."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from . import campaign, joint, lineage, qualification
from .common import canonical_json
from .receipt import _digest
from .workflow import bounded_artifact


def _inputs(proof: Any) -> tuple[dict, dict, dict]:
    campaign._keys(bounded_artifact(proof), "advancement_proof_version", "archive", "previous", "successor")
    campaign._need(proof["advancement_proof_version"] == "1.0", "Unsupported advancement proof version.")
    archive, previous, successor = proof["archive"], proof["previous"], proof["successor"]
    lineage._envelope(archive)
    lineage._validate_selection(previous)
    lineage._validate_selection(successor)
    prior = previous["reviews"]
    requested = successor["reviews"]
    campaign._need(
        previous["origin"] == successor["origin"]
        and len(requested) > len(prior)
        and requested[: len(prior)] == prior,
        "Successor must strictly extend the previously selected reviews from the same origin.",
    )
    return archive, previous, successor


def _replay(archive: dict, previous: dict, successor: dict) -> tuple[dict, dict]:
    # Both terminal endpoints and their exact reports must reproduce independently.
    prefix = {**archive, "hops": archive["hops"][: len(previous["reviews"])]}
    return qualification.build(prefix, previous), qualification.build(archive, successor)


def proof(archive: Any, previous: Any, successor: Any) -> dict:
    result = {
        "advancement_proof_version": "1.0",
        "archive": archive,
        "previous": previous,
        "successor": successor,
    }
    _replay(*_inputs(result))
    return deepcopy(result)


def evidence(members: dict) -> dict:
    joint.validate_names(list(members))
    for item in members.values():
        _inputs(item)
    return bounded_artifact({"advancement_evidence_version": "1.0", "proofs": members})


def _summary(report: dict) -> dict:
    return {
        "roster_digest": report["review"]["roster_digest"],
        "decision": report["decision"],
        "conflicts": report["review"]["conflicts"],
        "consumers": report["consumers"],
    }


def _assess(roster: Any, delivery: Any, policy: Any, target: Any, supplied: Any) -> tuple[dict, dict]:
    before = joint.qualify(roster, delivery, policy)
    campaign._keys(bounded_artifact(target), "roster_version", "pins")
    campaign._need(
        target["roster_version"] == "1.0"
        and isinstance(target["pins"], dict)
        and target["pins"].keys() == roster["pins"].keys(),
        "Target roster must retain exactly the independently selected consumer names.",
    )
    joint.assemble("joint-roster", target["pins"])
    changed = {name for name, pin in roster["pins"].items() if pin != target["pins"][name]}
    campaign._keys(bounded_artifact(supplied), "advancement_evidence_version", "proofs")
    campaign._need(
        supplied["advancement_evidence_version"] == "1.0"
        and isinstance(supplied["proofs"], dict)
        and bool(changed)
        and supplied["proofs"].keys() == changed,
        "Supply evidence for exactly the consumers whose pins change.",
    )
    proofs = supplied["proofs"]
    # Each native qualification is bounded independently. Also cap cumulative lineage replay in a batch.
    prepared = {name: _inputs(item) for name, item in proofs.items()}
    work = sum(
        len(previous["reviews"]) + len(successor["reviews"]) for _, previous, successor in prepared.values()
    )
    campaign._need(work <= 32, "A roster amendment can replay at most 32 previous and successor hops.")

    packs = dict(delivery["packs"])
    changes = {}
    for name in sorted(changed):
        item = proofs[name]
        original, successor_pack = _replay(*prepared[name])
        campaign._need(
            qualification._pin(original) == roster["pins"][name],
            "Replayed predecessor differs from the consumer's current independent pin.",
        )
        campaign._need(
            qualification._pin(successor_pack) == target["pins"][name],
            "Replayed successor differs from the consumer's independently selected target pin.",
        )
        prior = item["previous"]["reviews"]
        successor = item["successor"]["reviews"]
        changes[name] = {
            "previous_pack": roster["pins"][name]["pack_digest"],
            "successor_pack": target["pins"][name]["pack_digest"],
            "previous_hops": len(prior),
            "successor_hops": len(successor),
            "appended_reviews": successor[len(prior) :],
        }
        packs[name] = successor_pack
    updated = bounded_artifact({"delivery_version": "1.0", "packs": packs})
    after = joint.qualify(target, updated, policy)
    result = bounded_artifact(
        {
            "advancement_review_version": "1.0",
            "candidate_policy": after["candidate_policy"],
            "previous_delivery": _digest(delivery),
            "successor_delivery": _digest(updated),
            "evidence_digest": _digest(supplied),
            "changes": changes,
            "before": _summary(before),
            "after": _summary(after),
            "ready": after["qualifies"],
        }
    )
    return result, updated


def review(roster: Any, delivery: Any, policy: Any, target: Any, evidence: Any) -> dict:
    return _assess(roster, delivery, policy, target, evidence)[0]


def apply(roster: Any, delivery: Any, policy: Any, target: Any, evidence: Any, report: Any) -> dict:
    """Return an ordinary replacement delivery only after full review and qualification replay."""
    actual, updated = _assess(roster, delivery, policy, target, evidence)
    campaign._need(
        canonical_json(bounded_artifact(report)) == canonical_json(actual),
        "Amendment review differs from replay against the supplied inputs.",
    )
    campaign._need(actual["ready"], "All consumers must qualify under the target roster before applying.")
    return deepcopy(updated)
