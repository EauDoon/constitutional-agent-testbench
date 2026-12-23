"""CLI adapter for inspection and corpus workflows; all inputs are strict JSON."""

import argparse
from collections.abc import Callable
from typing import Any

from . import advancement, campaign, continuity, handoff, impact, joint, lineage, profiles, qualification, revision, succession
from .witness import (
    compare_witness_gates, compare_witnesses, witness_comparison_suite, witness_gate,
    witness_gate_suite, witness_map, witness_subset,
)
from .inspection import inspect_policy, inspect_suite
from .curation import select_unasserted, merge_suites, select_suite, select_changes, select_conflicts, reduce_suite
from .triage import triage_suite
from .corpus_receipt import create_suite_receipt, verify_suite_receipt
from .replay import create_replay_bundle, replay_bundle


from .suite import validate_suite_report
from .curation import capture_assertions, shard_suite, select_outcomes, deduplicate_suite, import_responses
from .inspection import diff_suites, audit_assertions
from .compare import migration_expectations, select_regressions
from .triage import check_suite

# Command: (ordered JSON inputs, library function, strict success field).
COMMANDS: dict[str, tuple[tuple[str, ...], Callable[..., Any], str | None]] = {"inspect-policy": (("policy",), inspect_policy, None)}
COMMANDS["inspect-suite"] = (("suite",), inspect_suite, "consistent_expectations")
COMMANDS["merge-suites"] = (("suite", "incoming"), merge_suites, None)
COMMANDS["select-regressions"] = (("policy", "candidate", "suite"), select_regressions, None)
COMMANDS["select-unasserted"] = (("policy", "suite"), select_unasserted, None)
COMMANDS["select-conflicts"] = (("suite",), select_conflicts, None)
COMMANDS["select-changes"] = (("suite", "incoming"), select_changes, None)
COMMANDS["select-suite"] = (("suite", "selection"), select_suite, None)
COMMANDS["triage-suite"] = (("policy", "suite"), triage_suite, "matches_expectations")
COMMANDS["reduce-suite"] = (("policy", "suite"), reduce_suite, None)
COMMANDS["create-suite-receipt"] = (("policy", "suite"), create_suite_receipt, None)
COMMANDS["verify-suite-receipt"] = (("policy", "suite", "receipt"), verify_suite_receipt, "verified")
COMMANDS["create-replay"] = (("policy", "suite"), create_replay_bundle, None)
COMMANDS["replay"] = (("bundle",), replay_bundle, "replay_passed")
COMMANDS["validate-suite"] = (('suite',), validate_suite_report, None)
COMMANDS["capture-assertions"] = (('policy', 'suite'), capture_assertions, None)
COMMANDS["diff-suites"] = (('suite', 'incoming'), diff_suites, 'identical')
COMMANDS["shard-suite"] = (('suite', 'partition'), shard_suite, None)
COMMANDS["select-outcomes"] = (('policy', 'suite', 'selection'), select_outcomes, None)
COMMANDS["deduplicate-suite"] = (('suite',), deduplicate_suite, None)
COMMANDS["audit-assertions"] = (('policy', 'suite'), audit_assertions, 'assertions_compatible')
COMMANDS["migration-expectations"] = (('policy', 'candidate', 'suite'), migration_expectations, 'no_regressions')
COMMANDS["check-suite"] = (('policy', 'suite'), check_suite, 'ready')
COMMANDS["import-responses"] = (('responses', 'expectations'), import_responses, None)

COMMANDS.update({
    "witness-map": (("policy", "suite"), witness_map, None),
    "witness-gate": (("policy", "suite", "rules"), witness_gate, "ready"),
    "witness-subset": (("policy", "suite", "rules"), witness_subset, None),
    "witness-gate-suite": (("policy", "suite", "rules"), witness_gate_suite, None),
    "witness-comparison-suite": (("policy", "candidate", "suite", "rules"), witness_comparison_suite, None),
    "compare-witness-gates": (("policy", "candidate", "suite", "rules"), compare_witness_gates, "retained_witnesses"),
    "compare-witnesses": (("policy", "candidate", "suite"), compare_witnesses, "retained_isolation"),
})

COMMANDS.update({
    "profile-manifest": (("roster", "delivery", "catalog", "request", "plan"), handoff.manifest, None),
    "handoff-locate": (("manifest",), handoff.locate, "ready"),
    "handoff-recover": (("manifest",), handoff.recover, None),
    "handoff-audit": (("manifest",), handoff.audit, "ready"),
    "handoff-redeliver": (("roster", "delivery", "catalog", "request", "plan", "audit"), handoff.redeliver, None),
    "profile-request": (("roster", "catalog", "placement"), profiles.request, None),
    "profile-plan": (("roster", "delivery", "catalog", "request"), profiles.plan, "ready"),
    "profile-verify": (("roster", "delivery", "catalog", "request", "report"), profiles.verify, "verified"),
    "profile-export": (("roster", "delivery", "catalog", "request", "report"), profiles.export, None),
    "joint-advance-proof": (("archive", "previous", "successor"), advancement.proof, None),
    "joint-advance-review": (("roster", "delivery", "policy", "target", "evidence"), advancement.review, "ready"),
    "joint-advance-apply": (("roster", "delivery", "policy", "target", "evidence", "report"), advancement.apply, None),
    "joint-obligations": (("roster", "delivery"), joint.reconcile, "directly_consistent"),
    "joint-qualify": (("roster", "delivery", "policy"), joint.qualify, "qualifies"),
    "joint-verify": (("roster", "delivery", "policy", "report"), joint.verify, "verified"),
    "consumer-pack": (('archive', 'selection'), qualification.build, None),
    "consumer-pin": (('archive', 'selection'), qualification.pin, None),
    "consumer-check": (('pack', 'pin', 'policy'), qualification.check, 'qualifies'),
    "consumer-verify": (('pack', 'pin', 'policy', 'report'), qualification.verify, 'verified'),
    "lineage-start": (('pin', 'state', 'contract'), lineage.start, None),
    "lineage-append": (('archive', 'pin', 'state', 'intent', 'review', 'contract'), lineage.append, None),
    "lineage-select": (('origin_pin', 'origin_state', 'origin_contract', 'reviews', 'destination_pin', 'destination_state', 'destination_contract'), lineage.select, None),
    "lineage-check": (('archive', 'selection'), lineage.check, 'verified'),
    "lineage-deliver": (('archive', 'selection'), lineage.deliver, None),
    "lineage-recover": (('archive', 'selection'), lineage.recover, None),
    "succession-review": (('previous_pin', 'previous', 'current_pin', 'current', 'contract', 'intent'), succession.review, 'ready'),
    "succession-issue": (('previous_pin', 'previous', 'current_pin', 'current', 'contract', 'intent', 'report'), succession.issue, None),
    "succession-verify": (('previous_pin', 'previous', 'current_pin', 'current', 'contract', 'intent', 'report', 'successor'), succession.verify, 'verified'),
    "continuity-contract": (('previous_pin', 'previous', 'request'), continuity.contract, None),
    "continuity-audit": (('previous_pin', 'previous', 'current_pin', 'current', 'contract'), continuity.audit, 'retained'),
    "continuity-verify": (('previous_pin', 'previous', 'current_pin', 'current', 'contract', 'report'), continuity.verify, 'verified'),
    "continuity-restore": (('previous_pin', 'previous', 'current_pin', 'current', 'contract', 'report'), continuity.restore, None),
    "revision-study": (('previous_pin', 'previous', 'current_pin', 'current'), revision.study, 'no_witness_loss'),
    "revision-verify": (('previous_pin', 'previous', 'current_pin', 'current', 'report'), revision.verify_study, 'verified'),
    "revision-plan": (('previous_pin', 'previous', 'current_pin', 'current', 'request'), revision.plan_recovery, 'ready'),
    "revision-apply": (('previous_pin', 'previous', 'current_pin', 'current', 'proposal'), revision.apply_recovery, None),
    "campaign-impact": (('state',), impact.campaign_impact, 'covered'),
    "campaign-preview": (('state', 'cohort', 'suite'), impact.preview_campaign, 'adds_witness'),
    "campaign-extend": (('state', 'cohort', 'suite'), impact.extend_campaign, None),
    "campaign-impact-close": (('state',), impact.close_impact, 'ready'),
    "campaign-impact-verify": (('frozen', 'state', 'closeout'), impact.verify_impact, 'verified'),
    "campaign-create": (('policy', 'candidate', 'config'), campaign.create_campaign, None),
    "campaign-enroll": (('state', 'cohort', 'suite'), campaign.enroll_campaign, None),
    "campaign-freeze": (('state',), campaign.freeze_campaign, None),
    "campaign-run": (('state', 'cohort'), campaign.run_campaign, None),
    "campaign-join": (('state', 'incoming'), campaign.join_campaign, None),
    "campaign-findings": (('state',), campaign.campaign_findings, None),
    "campaign-review": (('state', 'decision'), campaign.review_campaign, None),
    "campaign-close": (('state',), campaign.close_campaign, 'ready'),
    "campaign-verify": (('frozen', 'state', 'closeout'), campaign.verify_campaign, 'verified'),
    "campaign-compare": (('state', 'incoming'), campaign.compare_campaigns, None),
})

# One-line purpose per table-driven command, worded from docs/OPERATOR.md and
# docs/CORPUS.md. Used as both the --help listing entry and the description.
COMMAND_HELP = {
    "profile-manifest": "Recompute a qualified placement and fingerprint every expected named native component.",
    "handoff-locate": "Match unordered backup copies to manifest slots and qualify the reconstructed groups.",
    "handoff-recover": "Recover one exact native component from explicitly supplied local backup copies.",
    "handoff-audit": "Check recipient files against an independent manifest and replay complete native groups.",
    "handoff-redeliver": "Replay the source and return a particular component requested by the recipient audit.",
    "profile-request": "Bind the complete roster, candidate catalog, co-location requirements and profile limit.",
    "profile-plan": "Find the minimum qualifying policy profiles covering every selected consumer.",
    "profile-verify": "Recompute a placement and verify its full decision and profile assignments.",
    "profile-export": "Replay a complete placement and export a native policy, roster, delivery or qualification.",
    "joint-advance-proof": "Package a replayed consumer selection and its strictly extended successor from one native archive.",
    "joint-advance-review": "Replay proposed consumer advances and qualify the full original membership on the candidate.",
    "joint-advance-apply": "Replay an accepted advancement review and export an ordinary delivery for the target roster.",
    "joint-obligations": "Locate incompatible requirements across independently selected consumers.",
    "joint-qualify": "Evaluate one policy across a pinned consumer roster and attribute each conflict or mismatch.",
    "joint-verify": "Replay a joint decision against the original roster, deliveries and policy.",
    "consumer-pack": "Export only selected terminal fixtures and obligations from a verified decision history.",
    "consumer-pin": "Independently derive the fingerprint of the selected portable qualification pack.",
    "consumer-check": "Test a prospective policy against pinned terminal obligations and diagnose changed rule failures.",
    "consumer-verify": "Recompute a prospective-policy qualification report from its pinned inputs.",
    "lineage-start": "Start an offline delivery archive from a verified native continuity contract.",
    "lineage-append": "Replay a succession decision against the preceding archived endpoint and append it.",
    "lineage-select": "Fingerprint the consumer's independently retained endpoints and ordered decisions.",
    "lineage-check": "Verify the selected ordered decision path and identify the last independently verified prefix.",
    "lineage-deliver": "Export the native terminal contract only after complete selected-path replay.",
    "lineage-recover": "Export the verified archive prefix for recovery and resume.",
    "succession-review": "Examine each predecessor anchor against explicitly declared current transitions.",
    "succession-issue": "Replay an accepted succession review and export a native continuity contract.",
    "succession-verify": "Independently reproduce the reviewed lineage and the complete successor contract.",
    "continuity-contract": "Pin selected source fixtures, rule direction and whole-case verdicts to named target cohorts.",
    "continuity-audit": "Check the exact critical behavior, expectations and enrolled location of each selected fixture.",
    "continuity-verify": "Independently replay the critical-witness audit against both frozen scopes.",
    "continuity-restore": "Reconstruct missing exact fixtures only when the target policies preserve their critical behavior.",
    "revision-study": "Cross-test two pinned policy pairs on both corpora to separate witness changes.",
    "revision-verify": "Recompute all four cells and verify the complete revision study.",
    "revision-plan": "Find prior cases that witness selected gaps under the current policy pair.",
    "revision-apply": "Replay a complete recovery proposal and export a new frozen checkpoint.",
    "campaign-impact": "Identify changed rule definitions and the fixtures that distinguish them.",
    "campaign-preview": "Try a proposed fixture cohort and report which definition gaps it addresses.",
    "campaign-extend": "Freeze an expanded plan and preserve its verified cohort checkpoints.",
    "campaign-impact-close": "Gate operator closeout on witnessed definition changes and complete review.",
    "campaign-impact-verify": "Independently replay the stronger definition-evidence closeout.",
    "campaign-create": "Create a local campaign for a baseline and candidate policy.",
    "campaign-enroll": "Enroll a named fixture suite in a draft campaign.",
    "campaign-freeze": "Freeze the policy pair and enrolled cohorts for independent runs.",
    "campaign-run": "Evaluate one enrolled cohort and save a replayable checkpoint.",
    "campaign-join": "Combine compatible parallel checkpoints and review histories.",
    "campaign-findings": "Inspect migration drift and expectation failures by cohort and case.",
    "campaign-review": "Record or revise an operator disposition against one exact finding.",
    "campaign-close": "Recompute evidence and gate closeout on coverage and operator review.",
    "campaign-verify": "Replay a closeout against a separately retained frozen campaign.",
    "campaign-compare": "Compare two fully run campaigns and distinguish corpus churn from finding changes.",
    "witness-map": "Find isolated negative fixtures, guard skips and rules failing only together.",
    "witness-gate": "Require isolated negatives and applicable positives for selected rule IDs.",
    "witness-subset": "Export independent negative fixtures for each selected rule in source order.",
    "witness-gate-suite": "Export both sides of the witness gate for the selected rules in source order.",
    "witness-comparison-suite": "Export the first selected witnesses under both policies for a gate comparison.",
    "compare-witness-gates": "Check selected rules for lost isolated failures or applicable passes after a revision.",
    "compare-witnesses": "Compare isolated witness coverage before and after a policy change.",
    "inspect-policy": "Inventory rule kinds, paths and ancestors without values.",
    "inspect-suite": (
        "Find repeated responses and conflicting expectations without values; "
        "strict exit fails on conflicting expectations."
    ),
    "merge-suites": "Append same-version suites, rejecting duplicate IDs by default, or apply reviewed expectations.",
    "select-regressions": "Export cases with new migration failures in suite order for replay.",
    "select-conflicts": "Export conflicting response groups and isolated contradictions in suite order.",
    "select-changes": "Export added or modified cases in incoming order for replay.",
    "select-suite": "Select exact case IDs from a suite, preserving source order.",
    "triage-suite": (
        "Group failed expectations by rule, path and reason; strict exit fails "
        "on mismatched expectations."
    ),
    "reduce-suite": "Keep a deterministic subset that preserves every observed outcome.",
    "create-suite-receipt": "Bind a suite and its results to a recomputable receipt.",
    "verify-suite-receipt": (
        "Recompute a suite receipt; strict exit fails on inconsistent bindings."
    ),
    "create-replay": "Package policy, suite and receipt into one portable replay bundle.",
    "replay": (
        "Recompute a replay bundle; strict exit needs valid bindings and "
        "matching expectations."
    ),
    "validate-suite": "Validate a version 1.0 or 1.1 suite without evaluating a policy.",
    "capture-assertions": (
        "Record observed rule results as version 1.1 assertions once existing "
        "expectations match."
    ),
    "diff-suites": (
        "Report case, field and order changes without values; strict exit fails "
        "on any difference."
    ),
    "shard-suite": "Split by round robin, response group or expected verdict.",
    "select-outcomes": "Select matched, mismatched, passed or failed cases into a new suite.",
    "deduplicate-suite": "Keep the first case of each identical response and expectation.",
    "audit-assertions": (
        "Check rule assertions against the policy; strict exit fails on "
        "incompatible assertions."
    ),
    "migration-expectations": (
        "Compare expectation outcomes between two policies; strict exit fails "
        "on regressions."
    ),
    "check-suite": (
        "Run lint, consistency, assertion and regression preflight; strict exit "
        "requires all four."
    ),
    "import-responses": "Import responses with verdicts supplied by position or by ID.",
    "select-unasserted": "Export fixtures missing at least one selected rule assertion.",
}


def add_operation_parsers(subparsers: Any) -> None:
    for name, (fields, _, strict_field) in COMMANDS.items():
        summary = COMMAND_HELP[name]
        parser = subparsers.add_parser(name, help=summary, description=summary, allow_abbrev=False)
        for field in fields:
            parser.add_argument(field, help=f"{field} JSON path, or - for stdin")
        parser.add_argument("--output", metavar="PATH", help="atomically export JSON; never overwrite an input")
        if name == "select-suite":
            parser.add_argument("--with-peers", action="store_true",
                                help="include every case sharing a selected response")
            parser.add_argument("--exclude", action="store_true",
                                help="export the remaining cases instead of the selection")
        if name == "merge-suites":
            parser.add_argument("--rename", action="append", nargs=2, metavar=("OLD", "NEW"),
                                help="restore labels for a reviewed unique rename with --restore-labels")
            parser.add_argument("--require-consistent", action="store_true",
                                help="stop before export if the merged expectations contradict each other")
            mode = parser.add_mutually_exclusive_group()
            mode.add_argument("--restore-labels", action="store_true",
                              help="recover earlier labels on matching IDs with unchanged response data")
            mode.add_argument("--skip-identical", action="store_true",
                              help="retry an import, skipping only identical cases with the same ID")
            mode.add_argument("--apply-expectations", action="store_true",
                              help="update verdicts and supplied rule expectations for unchanged existing responses")
            mode.add_argument("--replace-expectations", action="store_true",
                              help="replace verdicts and full explicit assertion maps on reviewed responses")
            mode.add_argument("--restore-order", action="append", metavar="SOURCE",
                              help="restore source suite order and check complete unchanged response coverage")
        if name == "import-responses":
            parser.add_argument("--drop-id-field", action="store_true",
                                help="omit the top-level join field from the evaluated response")
            parser.add_argument("--id-field", action="append", metavar="KEY",
                                help="use this top-level string field to join verdicts by ID")
        if name == "select-unasserted":
            parser.add_argument("--rule", action="append", metavar="ID",
                                help="check this rule for missing assertions, repeat to check several")
        if name == "capture-assertions":
            parser.add_argument("--rule", action="append", metavar="ID",
                                help="capture this rule while retaining other assertions, repeat for distinct rules")
        if name == "select-outcomes":
            mode = parser.add_mutually_exclusive_group()
            mode.add_argument("--rule", action="append", metavar="ID",
                              help="select by one rule, excluding unasserted cases from matched and mismatched")
            mode.add_argument("--any-rule", action="append", metavar="ID",
                              help="select cases where any named rule has the requested outcome, repeat for more rules")
            mode.add_argument("--all-rule", action="append", metavar="ID",
                              help="require the outcome on every named rule, repeat for more rules")
        if name == "select-changes":
            parser.add_argument("--novel-responses", action="store_true",
                                help="replay incoming cases with response content absent from the earlier suite")
            parser.add_argument("--include-renames", action="store_true",
                                help="include unique possible renames with edited labels in --expectations-only")
            parser.add_argument("--expectations-only", action="store_true",
                                help="review verdict and rule edits on unchanged responses only")
            parser.add_argument("--removed", action="store_true",
                                help="export only deleted cases from the earlier suite in original order")
        if name == "shard-suite":
            parser.add_argument("--extend-from", action="append", metavar="SOURCE",
                                help="preserve grouped assignments made with the same mode and shard count")
            parser.add_argument("--stratify-groups", action="store_true",
                                help="spread verdicts while keeping identical responses together")
            parser.add_argument("--balance-verdicts", action="store_true",
                                help="spread expected passes and failures evenly across shards")
            parser.add_argument("--group-responses", action="store_true",
                                help="keep equal responses together, balancing by group size")
        if name == "inspect-suite":
            parser.add_argument("--explain-conflicts", action="store_true",
                                help="show which cases disagree on each rule, verdict or impossible pass")
        if name == "deduplicate-suite":
            parser.add_argument("--keep", action="append", metavar="ID",
                                help="keep this representative instead of the first duplicate, once per group")
            parser.add_argument("--combine-assertions", action="store_true",
                                help="keep the first ID per response and combine compatible rule expectations")
        if name == "triage-suite":
            parser.add_argument("--group-assertions", action="store_true",
                                help="group mismatches by rule and expected and observed reason codes")
            parser.add_argument("--explain-assertions", action="store_true",
                                help="pair each mismatched assertion with its observed result or null for absent rules")
        if name == "select-regressions":
            parser.add_argument("--rule", action="append", metavar="ID",
                                help="export only new mismatches on these asserted rules (repeatable)")
        if name == "reduce-suite":
            parser.add_argument("--keep-case", action="append", metavar="ID",
                                help="preserve a named case even when another covers the same outcomes (repeatable)")
            parser.add_argument("--min-distinct", action="append", type=int, metavar="N",
                                help="retain at least N distinct responses for each observed rule and reason")
            parser.add_argument("--preserve-witnesses", action="store_true",
                                help="also retain an isolated failure for each rule that has one")
        if name in ("migration-expectations", "select-regressions"):
            parser.add_argument("--by-assertion", action="store_true",
                                help="consider verdict and rule assertion changes even within mismatched cases")
        if name in ("witness-gate", "witness-gate-suite"):
            parser.add_argument("--all-failure-reasons", action="store_true",
                                help="require isolated cases for every failure reason of each selected rule")
        if name == "compare-witness-gates":
            parser.add_argument("--include-witnesses", action="store_true",
                                help="include first witness case IDs for every selected rule in both revisions")
            parser.add_argument("--require-ready", action="store_true",
                                help="return 1 unless the candidate has both witnesses for every selected rule")
        if name == "handoff-audit":
            parser.add_argument("--item", nargs=3, metavar=("PROFILE", "COMPONENT", "PATH"), action="append", default=[],
                                help="explicitly named native component file, repeat for each file received")
        if name in ("handoff-locate", "handoff-recover"):
            parser.add_argument("--copy", nargs=2, metavar=("ID", "PATH"), action="append", default=[],
                                help="explicit backup copy identifier and path, repeat for each copy")
        if name in ("profile-export", "handoff-redeliver", "handoff-recover"):
            parser.add_argument("--profile", required=True, help="profile name from the accepted plan")
            parser.add_argument("--component", required=True, choices=profiles.COMPONENTS, help="native artifact to export")
        if strict_field:
            condition = f"return 1 unless the result's {strict_field} is true"
            if name == "migration-expectations":
                condition = "return 1 for new failing cases or, with --by-assertion, any new mismatch"
            parser.add_argument(
                "--strict-exit",
                action="store_true",
                help=condition,
            )


def run_operation(arguments: argparse.Namespace, load: Callable[[str], Any]) -> Any:
    fields, function, _ = COMMANDS[arguments.command]
    inputs = (load(getattr(arguments, field)) for field in fields)
    if arguments.command == "import-responses":
        if arguments.id_field is not None and len(arguments.id_field) != 1:
            from .workflow import WorkflowInputError
            raise WorkflowInputError("Supply one ID field for the response batch.")
        return function(*inputs, id_field=arguments.id_field[0] if arguments.id_field else None,
                        drop_id_field=arguments.drop_id_field)
    if arguments.command in ("capture-assertions", "select-unasserted"):
        return function(*inputs, rules=arguments.rule)
    if arguments.command == "select-outcomes":
        return function(*inputs, rule=arguments.rule, any_rules=arguments.any_rule, all_rules=arguments.all_rule)
    if arguments.command == "select-changes":
        return function(*inputs, removed=arguments.removed, expectations_only=arguments.expectations_only,
                        include_renames=arguments.include_renames, novel_responses=arguments.novel_responses)
    if arguments.command == "shard-suite":
        reference = {} if arguments.extend_from is None else {"extend_from": load(arguments.extend_from)}
        return function(*inputs, group_responses=arguments.group_responses,
                        balance_verdicts=arguments.balance_verdicts, stratify_groups=arguments.stratify_groups,
                        **reference)
    if arguments.command == "select-suite":
        return function(*inputs, with_peers=arguments.with_peers, exclude=arguments.exclude)
    if arguments.command == "merge-suites":
        if arguments.restore_order is not None:
            return function(*inputs, restore_order=load(arguments.restore_order),
                            renames=arguments.rename, require_consistent=arguments.require_consistent)
        return function(*inputs, skip_identical=arguments.skip_identical,
                        apply_expectations=arguments.apply_expectations,
                        replace_expectations=arguments.replace_expectations, restore_labels=arguments.restore_labels,
                        renames=arguments.rename, require_consistent=arguments.require_consistent)
    if arguments.command == "inspect-suite":
        return function(*inputs, explain_conflicts=arguments.explain_conflicts)
    if arguments.command == "deduplicate-suite":
        return function(*inputs, combine_assertions=arguments.combine_assertions, keep=arguments.keep)
    if arguments.command == "triage-suite":
        return function(*inputs, explain_assertions=arguments.explain_assertions,
                        group_assertions=arguments.group_assertions)
    if arguments.command == "reduce-suite":
        return function(*inputs, preserve_witnesses=arguments.preserve_witnesses,
                        min_distinct=arguments.min_distinct, keep_cases=arguments.keep_case)
    if arguments.command == "select-regressions":
        return function(*inputs, by_assertion=arguments.by_assertion, rules=arguments.rule)
    if arguments.command == "migration-expectations":
        return function(*inputs, by_assertion=arguments.by_assertion)
    if arguments.command in ("witness-gate", "witness-gate-suite"):
        return function(*inputs, all_failure_reasons=arguments.all_failure_reasons)
    if arguments.command == "compare-witness-gates":
        return function(*inputs, include_witnesses=arguments.include_witnesses)
    if arguments.command in ("handoff-locate", "handoff-recover"):
        campaign._need(sum(path == "-" for _, path in arguments.copy) + (arguments.manifest == "-") <= 1,
                       "Only one JSON input may be read from standard input per command.")
        args = (load(arguments.manifest), arguments.copy, load)
        if arguments.command == "handoff-recover":
            return handoff.recover(*args, arguments.profile, arguments.component)
        return handoff.locate(*args)
    if arguments.command == "handoff-audit":
        campaign._need(sum(path == "-" for _, _, path in arguments.item) + (arguments.manifest == "-") <= 1,
                       "Only one JSON input may be read from standard input per command.")
        return handoff.audit(load(arguments.manifest), arguments.item, load)
    if arguments.command in ("profile-export", "handoff-redeliver"):
        return function(*inputs, arguments.profile, arguments.component)
    return function(*inputs)
