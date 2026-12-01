"""Portable replay of an independently selected path through succession decisions."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from . import campaign, continuity, revision, succession
from .common import TestbenchError, canonical_json
from .receipt import _digest
from .workflow import bounded_artifact

MAX_HOPS = 8


def _origin(pin: Any, state: Any, contract: Any) -> dict:
    plan = revision._pinned(pin, state)
    campaign._need(isinstance(contract, dict) and "request" in contract, "Expected a native continuity contract.")
    actual = continuity._contract(pin, plan, contract["request"])
    campaign._need(canonical_json(actual) == canonical_json(bounded_artifact(contract)),
                   "Contract differs from its pinned source campaign.")
    return {"plan": state["plan_digest"], "checkpoint": _digest(state), "contract": _digest(actual)}


def start(pin: Any, state: Any, contract: Any) -> dict:
    _origin(pin, state, contract)
    return deepcopy(bounded_artifact({"lineage_version": "1.0", "origin": {"pin": pin, "state": state, "contract": contract},
                                      "hops": []}))


def _list(value: Any) -> None:
    campaign._need(isinstance(value, list) and len(value) <= MAX_HOPS, "A lineage can contain at most eight decisions.")


def select(origin_pin: Any, origin_state: Any, origin_contract: Any, reviews: Any,
           destination_pin: Any, destination_state: Any, destination_contract: Any) -> dict:
    """Fingerprint separate consumer-held artifacts. Selection does not approve a delivery."""
    _list(bounded_artifact(reviews))
    for report in reviews:
        campaign._need(isinstance(report, dict) and report.get("succession_version") == "1.0"
                       and report.get("ready") is True, "Select only reviewed, ready succession reports.")
    return {"selection_version": "1.0", "origin": _origin(origin_pin, origin_state, origin_contract),
            "reviews": [_digest(r) for r in reviews],
            "destination": _origin(destination_pin, destination_state, destination_contract)}


def _validate_selection(value: Any) -> None:
    bounded_artifact(value)
    campaign._keys(value, "selection_version", "origin", "reviews", "destination")
    campaign._need(value["selection_version"] == "1.0", "Unsupported lineage selection.")
    _list(value["reviews"])
    for role in ("origin", "destination"):
        endpoint = value[role]
        campaign._keys(endpoint, "plan", "checkpoint", "contract")
        campaign._need(all(campaign._hex(s) for s in endpoint.values()), "Invalid endpoint fingerprint.")
    campaign._need(all(campaign._hex(s) for s in value["reviews"]), "Invalid decision fingerprint.")


def _envelope(archive: Any) -> None:
    bounded_artifact(archive)
    campaign._keys(archive, "lineage_version", "origin", "hops")
    campaign._need(archive["lineage_version"] == "1.0", "Unsupported lineage archive.")
    _list(archive["hops"])


def _advance(prior: dict, hop: Any) -> dict:
    campaign._keys(hop, "pin", "state", "intent", "review", "contract")
    result = succession.verify(prior["pin"], prior["state"], hop["pin"], hop["state"], prior["contract"],
                               hop["intent"], hop["review"], hop["contract"])
    campaign._need(result["verified"], "Succession decision differs from native replay.")
    return {"plan": hop["state"]["plan_digest"], "checkpoint": _digest(hop["state"]),
            "contract": result["successor_digest"]}


def append(archive: Any, pin: Any, state: Any, intent: Any, review: Any, contract: Any) -> dict:
    _envelope(archive)
    campaign._need(len(archive["hops"]) < MAX_HOPS, "Lineage is at its eight-decision limit.")
    prior = archive["origin"]
    campaign._keys(prior, "pin", "state", "contract")
    _origin(prior["pin"], prior["state"], prior["contract"])
    incoming = {"pin": pin, "state": state, "intent": intent, "review": review, "contract": contract}
    hops = [*archive["hops"], incoming]
    result = bounded_artifact({**archive, "hops": hops})
    for hop in hops:
        _advance(prior, hop)
        prior = hop
    return deepcopy(result)


def check(archive: Any, selection: Any) -> dict:
    _envelope(archive)
    _validate_selection(selection)
    pins = selection["reviews"]
    matched = []
    last = None
    reason = "verified"
    prior = archive["origin"]
    try:
        campaign._keys(prior, "pin", "state", "contract")
        actual = _origin(prior["pin"], prior["state"], prior["contract"])
        if actual == selection["origin"]:
            last = actual
        else:
            reason = "origin_pin_mismatch"
    except TestbenchError:
        reason = "invalid_origin"

    if last is not None:
        for idx, digest in enumerate(pins):
            if idx == len(archive["hops"]):
                reason = "missing_hop"
                break
            hop = archive["hops"][idx]
            if not isinstance(hop, dict) or "review" not in hop or _digest(hop["review"]) != digest:
                reason = "review_pin_mismatch"
                break
            try:
                last = _advance(prior, hop)
            except TestbenchError:
                reason = "invalid_hop"
                break
            matched.append(digest)
            prior = hop
        else:
            if last != selection["destination"]:
                reason = "destination_pin_mismatch"
            elif len(archive["hops"]) > len(pins):
                reason = "unselected_suffix"

    return {"verified": reason == "verified", "reason": reason, "verified_hops": len(matched),
            "selected_hops": len(pins), "verified_reviews": matched, "last_verified": last,
            "selection_digest": _digest(selection), "prefix_recoverable": last is not None and reason != "destination_pin_mismatch"}


def deliver(archive: Any, selection: Any) -> dict:
    report = check(archive, selection)
    campaign._need(report["verified"], "Selected lineage is incomplete or inconsistent; cannot deliver contract.")
    terminal = archive["hops"][-1] if archive["hops"] else archive["origin"]
    return deepcopy(terminal["contract"])


def recover(archive: Any, selection: Any) -> dict:
    report = check(archive, selection)
    campaign._need(report["prefix_recoverable"], "Reconcile independent endpoint pins before recovering a prefix.")
    return deepcopy({**archive, "hops": archive["hops"][:report["verified_hops"]]})
