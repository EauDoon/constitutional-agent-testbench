"""Command line interface with stable JSON output."""

from __future__ import annotations

import argparse
import difflib
import os
import re
import textwrap
import sys
import unicodedata
from pathlib import Path
from collections.abc import Sequence
from typing import Any

from ._version import __version__
from .common import (
    JsonInputError,
    JsonOutputError,
    TestbenchError,
    load_json,
    load_json_stream,
    read_text,
    read_text_stream,
    stable_json,
    write_json,
    write_text,
)
from .evaluator import evaluate_response
from .policy import validate_policy
from .precedence import check_order_conformance
from .synthetic import generate_synthetic_cases
from .authoring import lint_policy
from .drafting import draft_policy
from .explain import explain_response
from .probes import generate_rule_probes
from .suite import evaluate_suite
from .coverage import compare_coverage, restore_coverage, suite_coverage
from .compare import compare_policies
from .receipt import create_receipt, verify_receipt
from .authorization import (DEFAULT_AUTHORIZATION_TTL_SECONDS, MAX_AUTHORIZATION_TTL_SECONDS,
                            create_authorization, utc_now, verify_authorization)
from .decision_log import (DECISION_LOG_FORMATS, compare_decision_log, import_decision_log,
                           parse_decision_log_text)
from . import advancement, joint, profiles
from .rendering import FORMATS, render_evaluation, render_suite
from .operations import COMMANDS, add_operation_parsers, run_operation


class CliUsageError(TestbenchError):
    """Raised for invalid command line arguments."""

    code = "INVALID_COMMAND"


class _HelpRequested(Exception):
    """Argparse already printed help; main() should return success."""


def _usage_error_message(message: str) -> str:
    """Map argparse failures onto stable usage errors that never echo a token.

    Option names, argument names and choices come from this module's own parser.
    Whatever the caller typed stays out of the message.
    """

    lowered = message.lower()
    hint = "Use --help to inspect usage."
    named = re.match(r"argument ([^:]+): ", message)
    option = named.group(1) if named else None
    if "invalid choice" in lowered:
        if option not in (None, "COMMAND"):
            # The rejected token precedes the last "choose from", so it cannot
            # reach the choices taken here.
            choices = message.rpartition("(choose from ")[2].rstrip(")").replace("'", "")
            return f"{option} must be one of: {choices}. {hint}"
        typed = re.search(r"invalid choice: '([^']*)'", message)
        close = difflib.get_close_matches(typed.group(1), GROUPED_COMMANDS, n=1) if typed else []
        suggestion = f" Did you mean {close[0]}?" if close else ""
        return f"Unknown command.{suggestion} Use --help to list available commands."
    if "unrecognized arguments" in lowered:
        return f"Unknown option or extra argument. {hint}"
    if "required: command" in lowered:
        return "A command is required. Use --help to list available commands."
    if "arguments are required: " in lowered:
        return f"Missing required argument: {message.partition('required: ')[2]}. {hint}"
    if option is not None and "expected" in lowered:
        return f"Missing value for {option}. {hint}"
    if option is not None and "invalid int value" in lowered:
        return f"{option} must be a whole number. {hint}"
    if "required" in lowered or "expected" in lowered or "too few" in lowered:
        return f"Missing required argument. {hint}"
    return f"Command arguments are invalid. {hint}"


#: Top-level help, grouped by what the operator is trying to do. Groups marked
#: True list names only, because they serve a specific longer workflow.
COMMAND_GROUPS: tuple[tuple[str, bool, tuple[str, ...]], ...] = (
    ("Start here", False, (
        "draft-policy", "validate-policy", "evaluate", "explain", "run-suite", "witness-map",
        "playground")),
    ("Write a policy", False, (
        "lint-policy", "inspect-policy", "check-order", "generate-synthetic", "generate-probes")),
    ("Build a fixture suite", False, (
        "import-responses", "validate-suite", "check-suite", "suite-coverage", "triage-suite",
        "inspect-suite", "capture-assertions", "audit-assertions", "merge-suites",
        "deduplicate-suite", "reduce-suite", "diff-suites", "shard-suite", "select-suite",
        "select-outcomes", "select-changes", "select-conflicts", "select-unasserted")),
    ("Prove that rules can fail", False, (
        "witness-gate", "witness-subset", "witness-gate-suite")),
    ("Change a policy safely", False, (
        "compare-policies", "migration-expectations", "select-regressions",
        "compare-witnesses", "compare-witness-gates", "witness-comparison-suite")),
    ("Keep evidence others can recompute", False, (
        "create-receipt", "verify-receipt", "create-suite-receipt", "verify-suite-receipt",
        "create-replay", "replay")),
    ("Work with other engines", False, (
        "compare-decision-log", "import-decision-log", "authorize", "verify-authorization")),
    ("Migration campaigns (docs/CAMPAIGNS.md)", True, (
        "campaign-create", "campaign-enroll", "campaign-freeze", "campaign-run", "campaign-join",
        "campaign-findings", "campaign-review", "campaign-close", "campaign-verify",
        "campaign-compare", "campaign-impact", "campaign-preview", "campaign-extend",
        "campaign-impact-close", "campaign-impact-verify")),
    ("Policy revisions and succession (docs/REVISION-STUDIES.md)", True, (
        "revision-study", "revision-verify", "revision-plan", "revision-apply",
        "continuity-contract", "continuity-audit", "continuity-verify", "continuity-restore",
        "succession-review", "succession-issue", "succession-verify")),
    ("One policy for several consumers (docs/JOINT-QUALIFICATION.md)", True, (
        "lineage-start", "lineage-append", "lineage-select", "lineage-check", "lineage-deliver",
        "lineage-recover", "consumer-pack", "consumer-pin", "consumer-check", "consumer-verify",
        "joint-roster", "joint-delivery", "joint-obligations", "joint-qualify", "joint-verify",
        "joint-advance-evidence", "joint-advance-proof", "joint-advance-review",
        "joint-advance-apply", "profile-catalog", "profile-request", "profile-plan",
        "profile-verify", "profile-export", "profile-manifest", "handoff-locate",
        "handoff-recover", "handoff-audit", "handoff-redeliver")),
)
GROUPED_COMMANDS = [name for _, _, names in COMMAND_GROUPS for name in names]


class JsonArgumentParser(argparse.ArgumentParser):
    """Argument parser that reports failures through the JSON error contract."""

    def error(self, message: str) -> None:
        raise CliUsageError(_usage_error_message(message))

    def _print_message(self, message: str, file: Any = None) -> None:
        """Write help or version text and flush it, failing closed.

        argparse swallows a failed write and leaves buffered text for the
        interpreter's exit-time flush, so a full device or a broken pipe ended
        with exit status 0 and no text. A closed standard output keeps the
        argparse fallback to standard error.
        """

        if not message:
            return
        stream = file or sys.stderr
        try:
            stream.write(message)
            stream.flush()
        except (AttributeError, OSError, ValueError) as exc:
            _release_failed_stream(stream)
            raise JsonOutputError(
                "Unable to write the help or version text to standard output."
            ) from exc

    def exit(self, status: int = 0, message: str | None = None) -> None:
        if status == 0 and message is None:
            raise _HelpRequested()
        if message:
            raise CliUsageError(_usage_error_message(message))
        raise CliUsageError("Command arguments are invalid. Use --help to inspect usage.")


class _TopLevelParser(JsonArgumentParser):
    """Show the command list grouped by task instead of as one long run."""

    def format_help(self) -> str:
        commands = next(action for action in self._actions
                        if isinstance(action, argparse._SubParsersAction))
        purposes = {choice.dest: choice.help or "" for choice in commands._choices_actions}
        options = self._get_formatter()
        options.start_section("Options")
        options.add_arguments(action for action in self._actions if action is not commands)
        options.end_section()
        column = 26
        lines = [self.format_usage().rstrip(), "", self.description or "", ""]
        for title, names_only, names in COMMAND_GROUPS:
            lines.append(f"{title}:")
            if names_only:
                lines.extend(textwrap.wrap(", ".join(names), 78, initial_indent="  ",
                                           subsequent_indent="  ", break_on_hyphens=False))
            for name in () if names_only else names:
                lead = f"  {name.ljust(column - 3)} " if len(name) < column - 2 else f"  {name}"
                if len(name) >= column - 2:
                    lines.append(lead)
                    lead = ""
                lines.extend(textwrap.wrap(purposes[name], 78, initial_indent=lead.ljust(column),
                                           subsequent_indent=" " * column))
            lines.append("")
        lines.extend([options.format_help().rstrip(), "", textwrap.fill(self.epilog or "", 78)])
        return "\n".join(lines) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = _TopLevelParser(
        prog="constitutional-agent-testbench",
        description="Evaluate structured JSON responses against declared rules.",
        epilog=(
            "Run COMMAND --help for its arguments. "
            "Results are JSON on stdout; evaluate and run-suite also accept "
            "--format text, markdown or junit. Controlled errors are JSON on stderr "
            "with exit code 2. Every JSON input path accepts '-' for "
            "standard input; at most one argument per command may use it. "
            "playground does not read '-' as standard input. Every command "
            "except playground accepts --output PATH to write the JSON result "
            "atomically instead of printing it; --output never accepts '-' and "
            "creates missing parent directories. Commands with --strict-exit "
            "return 1 for a valid negative result."
        ),
        allow_abbrev=False,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"constitutional-agent-testbench {__version__}",
        help="print the installed package version and exit",
    )
    # A metavar keeps the usage line and the listing heading readable; without it
    # argparse prints every command name twice in one brace-delimited run.
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND",
                                       parser_class=JsonArgumentParser)
    add_operation_parsers(subparsers)

    for name, purpose in (
        ("profile-catalog", "Assemble the operator-selected catalog of explicitly named policy files."),
        ("joint-roster", "Assemble an independent roster from explicitly named consumer pin files."),
        ("joint-delivery", "Assemble a delivery from explicitly named consumer pack files."),
        ("joint-advance-evidence", "Assemble named consumer proofs for a roster advancement review."),
    ):
        child = subparsers.add_parser(name, help=purpose, description=purpose, allow_abbrev=False)
        child.add_argument("--member", nargs=2, metavar=("NAME", "PATH"), action="append", required=True,
                           help="consumer name and JSON input path, repeat once per consumer")

    for name, inputs, help_text in (
        ("run-suite", ("suite",), "Run explicit fixture expectations; strict exit fails on mismatches."),
        ("suite-coverage", ("suite",), "Count observed rule outcomes and reason codes; strict exit requires both outcomes per rule, --strict-reasons every reachable reason code."),
        ("compare-policies", ("candidate", "suite"), "Compare migration impact; strict exit fails on changed rule results."),
        ("create-receipt", ("response",), "Bind inputs to a recomputable evaluation receipt."),
        ("verify-receipt", ("response", "receipt"), "Recompute a receipt; strict exit fails on inconsistent bindings."),
    ):
        command_parser = subparsers.add_parser(name, help=help_text,
                                               description=help_text, allow_abbrev=False)
        for field in ("policy", *inputs):
            command_parser.add_argument(field, help=f"{field} path, or - for standard input")
        if name != "create-receipt":
            command_parser.add_argument("--strict-exit", action="store_true",
                                        help="return 1 when the command's stated condition fails")
        if name == "suite-coverage":
            command_parser.add_argument("--min-distinct", action="append", type=int, metavar="N",
                                        help="return 1 for observed reasons with fewer than N distinct responses")
            command_parser.add_argument("--baseline", action="append", metavar="SUITE",
                                        help="compare observed rule reasons against this earlier suite")
            command_parser.add_argument("--fail-on-loss", action="store_true",
                                        help="return 1 for previously observed reasons absent now")
            command_parser.add_argument("--restore-distinct", action="append", type=int, metavar="N",
                                        help="with --restore-lost, recover up to N baseline responses per rule reason")
            command_parser.add_argument("--restore-lost", action="store_true",
                                        help="emit an executable suite with prior cases covering lost reasons")
            command_parser.add_argument(
                "--strict-reasons", action="store_true",
                help="return 1 unless every rule produced every reason code its kind can "
                     "emit; combined with --strict-exit, either gap returns 1")

    for name, help_text in (
        ("lint-policy", "Find conservative policy conflicts and duplicate constraints."),
        ("explain", "Explain path, type and bound failures without displaying candidate values."),
        ("generate-probes", "Generate verified targeted mutations and a regression suite."),
    ):
        command_parser = subparsers.add_parser(name, help=help_text,
                                               description=help_text, allow_abbrev=False)
        command_parser.add_argument("policy", help="policy path, or - for standard input")
        if name == "explain":
            command_parser.add_argument("response", help="response path, or - for standard input")
        if name != "generate-probes":
            command_parser.add_argument("--strict-exit", action="store_true",
                                        help="return 1 for a conflict or failed evaluation")

    draft_parser = subparsers.add_parser(
        "draft-policy",
        help="Draft a starter policy from responses you already accept.",
        description=(
            "Read a JSON array of accepted responses and draft a policy that every one of "
            "them passes. Fields present in all responses get a rule. With at least four "
            "responses, repeated values can also become an allowed set. Review the draft: "
            "it describes the sample, it does not prove the sample is right."
        ),
        allow_abbrev=False,
    )
    draft_parser.add_argument("responses", help="JSON array of responses, or - for standard input")
    draft_parser.add_argument("--policy-id", metavar="ID", default="drafted-policy",
                              help="policy_id for the draft (default drafted-policy)")
    draft_parser.add_argument("--with-notes", action="store_true",
                              help="wrap the policy with the fields that were left out and why")

    validate_parser = subparsers.add_parser(
        "validate-policy",
        help="Validate a version 1.0, 1.1 or 1.2 policy.",
        description="Validate a version 1.0, 1.1 or 1.2 policy and report its identifier and schema version.",
        allow_abbrev=False,
    )
    validate_parser.add_argument("policy", help="policy path, or - for standard input")

    evaluate_parser = subparsers.add_parser(
        "evaluate",
        help="Evaluate a candidate response.",
        description=(
            "Evaluate a candidate response against a version 1.0, 1.1 or 1.2 policy. "
            "Completed evaluations return exit code 0 even when passed is false "
            "unless --strict-exit is supplied."
        ),
        allow_abbrev=False,
    )
    evaluate_parser.add_argument("policy", help="policy path, or - for standard input")
    evaluate_parser.add_argument("response", help="response path, or - for standard input")
    evaluate_parser.add_argument(
        "--strict-exit",
        action="store_true",
        help="return 1 for valid nonconformance",
    )

    order_parser = subparsers.add_parser(
        "check-order",
        help="Exhaustively check peer-rule order conformance.",
        description=(
            "Run PrecedenceTrace against one fixed response and two to seven "
            "declared peer rules. Completed checks return exit code 0 even when "
            "the report is nonconforming unless --strict-exit is supplied."
        ),
        allow_abbrev=False,
    )
    order_parser.add_argument("policy", help="policy path, or - for standard input")
    order_parser.add_argument("response", help="response path, or - for standard input")
    order_parser.add_argument(
        "--strict-exit",
        action="store_true",
        help="return 1 for valid drift or nonconformance",
    )

    synthetic_parser = subparsers.add_parser(
        "generate-synthetic",
        help="Generate verified synthetic cases.",
        description=(
            "Generate a verified passing and failing case from a valid policy. "
            "Without --output the bundle is printed on stdout. --output writes "
            "the bundle to a file and prints a path-free acknowledgement; it "
            "does not accept '-'."
        ),
        allow_abbrev=False,
    )
    synthetic_parser.add_argument("policy", help="policy path, or - for standard input")
    synthetic_parser.add_argument(
        "--output",
        metavar="PATH",
        help="write the case bundle to PATH instead of stdout; does not accept '-'",
    )

    authorize_parser = subparsers.add_parser(
        "authorize",
        help="Evaluate one action and sign an allow or deny decision bound to its digest.",
        description=(
            "Evaluate one JSON action, such as a Consequence Rail ActionProposal, and "
            "sign an AuthorizationDecision v0.1 over its exact digest with an Ed25519 "
            "authorizer key. allow is true only when every rule passes; a deny is "
            "signed too. Signing needs the optional cryptography package."
        ),
        allow_abbrev=False,
    )
    authorize_parser.add_argument("policy", help="policy path, or - for standard input")
    authorize_parser.add_argument("action", help="action path, or - for standard input")
    authorize_parser.add_argument(
        "--private-key", metavar="PATH", required=True,
        help="unencrypted PKCS#8 PEM Ed25519 private key file; never echoed")
    authorize_parser.add_argument("--key-id", metavar="ID", required=True,
                                  help="key_id the verifier trusts in its authorizer role")
    authorize_parser.add_argument(
        "--decided-at", metavar="TIME",
        help="decision time such as 2026-11-28T02:30:00.000Z; defaults to now")
    authorize_parser.add_argument(
        "--ttl-seconds", metavar="SECONDS", type=int, default=DEFAULT_AUTHORIZATION_TTL_SECONDS,
        help=f"seconds until expires_at, 1 to {MAX_AUTHORIZATION_TTL_SECONDS} "
             f"(default {DEFAULT_AUTHORIZATION_TTL_SECONDS})")
    authorize_parser.add_argument("--require-recovery-preflight", action="store_true",
                                  help="ask the rail to require a recovery drill before the permit")
    authorize_parser.add_argument("--strict-exit", action="store_true",
                                  help="return 1 when the signed decision is a deny")

    verify_authorization_parser = subparsers.add_parser(
        "verify-authorization",
        help="Check a signed decision's key, signature, action binding, validity and evaluation.",
        description=(
            "Verify an AuthorizationDecision v0.1 against the authorizer role of a "
            "Consequence Rail trusted-keys document. --action checks the digest "
            "binding, --policy with --action recomputes the evaluation, and the "
            "validity window is checked at --now or the current time."
        ),
        allow_abbrev=False,
    )
    verify_authorization_parser.add_argument("decision", help="decision path, or - for standard input")
    verify_authorization_parser.add_argument("trusted_keys", metavar="trusted-keys",
                                             help="trusted-keys path, or - for standard input")
    verify_authorization_parser.add_argument("--action", metavar="PATH",
                                             help="action the decision must be bound to")
    verify_authorization_parser.add_argument("--policy", metavar="PATH",
                                             help="policy to recompute the evaluation with; needs --action")
    verify_authorization_parser.add_argument("--now", metavar="TIME",
                                             help="instant for the validity check; defaults to now")
    verify_authorization_parser.add_argument("--strict-exit", action="store_true",
                                             help="return 1 unless every requested check passed")

    for name, summary in (
        ("import-decision-log",
         "Import another engine's logged inputs and verdicts as a fixture suite."),
        ("compare-decision-log",
         "Replay another engine's decision log against a policy and report disagreements."),
    ):
        log_parser = subparsers.add_parser(
            name,
            help=summary,
            description=(
                summary + " The log is OPA decision log events (JSON Lines or an array), "
                "Cedar request and decision records, or a generic log. Reports name "
                "decisions and rules but never echo input values."
            ),
            allow_abbrev=False,
        )
        if name == "compare-decision-log":
            log_parser.add_argument("policy", help="policy path, or - for standard input")
        log_parser.add_argument("log", help="decision log path, or - for standard input")
        log_parser.add_argument("--format", dest="log_format", required=True,
                                choices=DECISION_LOG_FORMATS, help="decision log format")
        log_parser.add_argument("--result-path", metavar="PATH", default="allow",
                                help="field of an OPA result object holding the verdict (default allow)")
        log_parser.add_argument("--decision-path", metavar="PATH",
                                help="replay only OPA events whose path equals this value")
        log_parser.add_argument("--input-path", metavar="PATH",
                                help="replay this field of each input, such as context")
        if name == "compare-decision-log":
            log_parser.add_argument("--strict-exit", action="store_true",
                                    help="return 1 when any replayed decision disagrees")

    playground_parser = subparsers.add_parser(
        "playground",
        help="Open the offline policy playground.",
        description=(
            "Open the offline policy playground, or run its headless smoke check. "
            "Optional policy and response arguments are file paths; '-' is not "
            "read as standard input."
        ),
        allow_abbrev=False,
    )
    playground_parser.add_argument(
        "policy",
        nargs="?",
        help="optional policy file path",
    )
    playground_parser.add_argument(
        "response",
        nargs="?",
        help="optional response file path",
    )
    playground_parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="run the headless playground smoke check without opening a window",
    )
    playground_parser.add_argument(
        "--export-html",
        metavar="PATH",
        help="write the browser playground, with these documents loaded, to one offline HTML file",
    )
    for name in ("evaluate", "run-suite"):
        subparsers.choices[name].add_argument(
            "--format", choices=FORMATS, default="json",
            help="json (default), text for a terminal, markdown for a job summary or junit for a "
                 "test report; the exit code does not change")
    for name, command_parser in subparsers.choices.items():
        if name not in COMMANDS and name not in {"playground", "generate-synthetic"}:
            command_parser.add_argument("--output", metavar="PATH", help="atomically export JSON; never overwrite an input")
    return parser


def _relax_required_arguments(parser: argparse.ArgumentParser) -> None:
    """Allow a probe parse to finish when required positionals are absent.

    argparse reports missing required arguments before unrecognized ones, so an
    unknown option is otherwise classified as a missing path.
    """

    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            action.required = False
            for subparser in set(action._name_parser_map.values()):
                _relax_required_arguments(subparser)
            continue
        if action.option_strings:
            continue
        action.required = False
        if action.nargs is None:
            action.nargs = "?"


def _is_option_token(token: str) -> bool:
    """True for an option-like token, not for ``-`` or a negative number."""

    if len(token) < 2 or not token.startswith("-"):
        return False
    body = token[1:]
    if body[:1].isdigit() or (body[:1] == "." and len(body) > 1 and body[1].isdigit()):
        return False
    return True


def _option_takes_value(action: argparse.Action) -> bool:
    return action.nargs is None or (isinstance(action.nargs, int) and action.nargs > 0)


def _option_tables(
    parser: argparse.ArgumentParser,
) -> tuple[dict[str, bool], dict[str, dict[str, bool]]]:
    subparsers = next(
        action
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )

    def table(target: argparse.ArgumentParser) -> dict[str, bool]:
        found: dict[str, bool] = {}
        for action in target._actions:
            takes_value = _option_takes_value(action)
            for option in action.option_strings:
                found[option] = takes_value
        return found

    return table(parser), {
        name: table(subparser) for name, subparser in subparsers._name_parser_map.items()
    }


def _scan_unknown_option(tokens: list[str]) -> bool:
    """Find an unknown option argparse would hide behind another error.

    A value-taking flag does not consume a following option, so
    ``--output --bogus`` raises "expected one argument" before the unknown
    token is reported. An unknown option before an invalid command is reported
    as an unknown command instead.
    """

    main_options, by_command = _option_tables(_build_parser())
    command: str | None = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            return False
        if not _is_option_token(token):
            if command is None:
                command = token
            index += 1
            continue
        name, separator, _explicit = token.partition("=")
        lookup = name if separator else token
        options = by_command[command] if command in by_command else main_options
        if lookup not in options:
            return True
        if options[lookup] and not separator:
            following = index + 1
            if following < len(tokens) and not _is_option_token(tokens[following]):
                index = following + 1
                continue
        index += 1
    return False


def _requests_version(tokens: list[str]) -> bool:
    """True when --version precedes the command, where it is a top-level flag."""

    for token in tokens:
        if token == "--version":
            return True
        if token == "--" or not _is_option_token(token):
            return False
    return False


def _unknown_arguments(argv: Sequence[str] | None) -> bool:
    tokens = list(sys.argv[1:] if argv is None else argv)
    if any(token in {"-h", "--help"} for token in tokens):
        return False
    # The probe parse below would run the version action and print it a second
    # time. After a command, --version stays an unknown option.
    if _requests_version(tokens):
        return False
    if _scan_unknown_option(tokens):
        return True
    probe = _build_parser()
    _relax_required_arguments(probe)
    try:
        _namespace, extra = probe.parse_known_args(tokens)
    except (CliUsageError, _HelpRequested):
        return False
    return bool(extra)


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    try:
        parsed = _build_parser().parse_args(argv)
    except CliUsageError as exc:
        # argparse may report a missing argument first. Naming an unknown option
        # needs extra parses, so only a rejected command line pays for them.
        if _unknown_arguments(argv):
            raise CliUsageError(
                "Unknown option or extra argument. Use --help to inspect usage."
            ) from exc
        raise
    if parsed.command == "select-outcomes" and parsed.rule is not None:
        if len(parsed.rule) != 1:
            raise CliUsageError("Supply --rule only once for select-outcomes.")
        parsed.rule = parsed.rule[0]
    if parsed.command == "shard-suite" and parsed.extend_from is not None:
        if len(parsed.extend_from) != 1:
            raise CliUsageError("Supply --extend-from only once.")
        parsed.extend_from = parsed.extend_from[0]
    if parsed.command == "merge-suites" and parsed.restore_order is not None:
        if len(parsed.restore_order) != 1:
            raise CliUsageError("Supply --restore-order only once.")
        parsed.restore_order = parsed.restore_order[0]
    if parsed.command in ("suite-coverage", "reduce-suite") and parsed.min_distinct is not None:
        if len(parsed.min_distinct) != 1:
            raise CliUsageError("Supply --min-distinct only once.")
        parsed.min_distinct = parsed.min_distinct[0]
    if parsed.command == "suite-coverage":
        if parsed.baseline:
            if len(parsed.baseline) != 1:
                raise CliUsageError("Supply --baseline only once.")
            parsed.baseline = parsed.baseline[0]
        elif parsed.restore_lost or parsed.fail_on_loss:
            raise CliUsageError("Coverage recovery and loss checks require --baseline.")
        if parsed.restore_distinct is not None:
            if not parsed.restore_lost or len(parsed.restore_distinct) != 1:
                raise CliUsageError("Supply --restore-distinct once with --restore-lost.")
            parsed.restore_distinct = parsed.restore_distinct[0]
        if parsed.restore_lost and (parsed.fail_on_loss or parsed.strict_exit or parsed.strict_reasons
                                    or parsed.min_distinct is not None):
            raise CliUsageError("Run coverage gates separately from --restore-lost.")
    return parsed


def _is_blank_path(value: str) -> bool:
    """True when a path has no filename characters.

    ``str.strip`` covers Unicode spaces. Format and control characters such as
    a zero-width space or a BOM are blank as well, even though they are not
    stripped.
    """

    if not value.strip():
        return True
    return all(unicodedata.category(character)[0] in {"C", "Z"} for character in value)


def _guard_output(arguments):
    output = getattr(arguments, "output", None)
    if output is None:
        return
    if arguments.command == "generate-synthetic" and output == "-":
        raise CliUsageError("generate-synthetic --output writes a file and does not accept '-'.")
    if _is_blank_path(output) or output == "-":
        raise CliUsageError("--output writes a file and does not accept an empty path or '-'.")
    fields = (COMMANDS[arguments.command][0] if arguments.command in COMMANDS
              else ("policy", "response", "candidate", "suite", "receipt", "action",
                    "decision", "trusted_keys", "private_key", "log", "baseline", "responses"))
    try:
        destination = Path(output)
        inputs = [getattr(arguments, field, None) for field in fields]
        inputs.append(getattr(arguments, "restore_order", None))
        inputs.append(getattr(arguments, "extend_from", None))
        inputs.extend(path for _, path in getattr(arguments, "member", ()))
        inputs.extend(path for _, path in getattr(arguments, "copy", ()))
        inputs.extend(path for _, _, path in getattr(arguments, "item", ()))
        for raw in inputs:
            if raw and raw != "-":
                source = Path(raw)
                if destination.resolve() == source.resolve() or (
                    destination.exists() and source.exists() and destination.samefile(source)
                ):
                    raise CliUsageError("Output must not overwrite a command input.")
    except (OSError, ValueError, RuntimeError) as exc:
        raise CliUsageError("Output destination could not be safely resolved.") from exc


def _load_json_argument(path: str) -> Any:
    try:
        if path != "-":
            return load_json(path)
        # Python sets sys.stdin to None when descriptor 0 is closed at startup.
        if sys.stdin is None:
            raise JsonInputError("Standard input is closed, so '-' cannot be read.")
        return load_json_stream(getattr(sys.stdin, "buffer", sys.stdin))
    except JsonInputError as exc:
        exc.source = path
        raise


def _public_error(exc: TestbenchError, arguments: argparse.Namespace | None) -> dict[str, Any]:
    """Add the name of the argument that failed to load, never its path."""

    error = exc.public_error()
    source = getattr(exc, "source", None)
    if source is not None and arguments is not None:
        names = [name for name, value in vars(arguments).items()
                 if name != "command" and value == source]
        # The same path given twice cannot be attributed to one argument.
        if len(names) == 1:
            error["argument"] = names[0]
    return error


def _load_text_argument(path: str) -> str:
    if path != "-":
        return read_text(path)
    if sys.stdin is None:
        raise JsonInputError("Standard input is closed, so '-' cannot be read.")
    return read_text_stream(getattr(sys.stdin, "buffer", sys.stdin))


def _run_decision_log(arguments: argparse.Namespace) -> dict[str, Any]:
    options = {"log_format": arguments.log_format, "result_path": arguments.result_path,
               "decision_path": arguments.decision_path, "input_path": arguments.input_path}
    if arguments.command == "import-decision-log":
        return import_decision_log(parse_decision_log_text(_load_text_argument(arguments.log)),
                                   **options)
    if arguments.policy == "-" and arguments.log == "-":
        raise CliUsageError("Only one JSON input may be read from standard input per command.")
    policy = validate_policy(_load_json_argument(arguments.policy))
    return compare_decision_log(
        policy, parse_decision_log_text(_load_text_argument(arguments.log)), **options)


class _StreamUnavailable(Exception):
    """A standard stream is closed or failed while being written."""


def _release_failed_stream(stream) -> None:
    """Point a failed process stream at the null device.

    The interpreter flushes sys.stdout and sys.stderr again at exit. If that
    flush also fails, it prints a traceback and replaces the exit status with
    120. Streams that are not the process's own are left untouched.
    """

    if stream is None or (stream is not sys.__stdout__ and stream is not sys.__stderr__):
        return
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(null, stream.fileno())
        finally:
            os.close(null)
    except (OSError, ValueError):
        pass


def _write_json_stream(stream, value: Any) -> None:
    """Emit one stable JSON document. See ``_write_text_stream``."""

    _write_text_stream(stream, stable_json(value))


def _write_text_stream(stream, serialized: str) -> None:
    """Emit UTF-8 and LF without locale encoding or newline translation.

    Real process streams expose a binary buffer. Text-only streams remain
    supported for callers embedding main(), including StringIO captures.
    Raises _StreamUnavailable when the stream is closed or the write fails.
    """
    encoded = serialized.encode("utf-8")
    # Python sets a standard stream to None when its descriptor is closed at
    # startup; a broken pipe or full device fails the write or the flush.
    if stream is None:
        raise _StreamUnavailable()
    binary = getattr(stream, "buffer", None)
    try:
        if binary is not None:
            binary.write(encoded)
            binary.flush()
        else:
            stream.write(serialized)
            stream.flush()
    except (OSError, ValueError) as exc:
        _release_failed_stream(stream)
        raise _StreamUnavailable() from exc


def _write_error(error: dict[str, Any]) -> None:
    """Report a controlled error on stderr when stderr can still be written."""

    try:
        _write_json_stream(sys.stderr, error)
    except _StreamUnavailable:
        pass  # Nowhere is left to report it; exit status 2 still records it.


_MAX_PRIVATE_KEY_BYTES = 16_384


def _read_private_key(path: str) -> bytes:
    if path == "-" or _is_blank_path(path):
        raise CliUsageError("--private-key reads a file and does not accept '-'.")
    if not os.path.isfile(path):
        raise JsonInputError("--private-key must name a readable regular file.")
    try:
        with open(path, "rb") as handle:
            data = handle.read(_MAX_PRIVATE_KEY_BYTES + 1)
    except OSError as exc:
        raise JsonInputError("The private key file could not be read.") from exc
    if len(data) > _MAX_PRIVATE_KEY_BYTES:
        raise JsonInputError("The private key file is too large.")
    return data


def _run_authorization(arguments: argparse.Namespace) -> dict[str, Any]:
    if arguments.command == "authorize":
        if [arguments.policy, arguments.action].count("-") > 1:
            raise CliUsageError("Only one JSON input may be read from standard input per command.")
        key = _read_private_key(arguments.private_key)
        policy = validate_policy(_load_json_argument(arguments.policy))
        return create_authorization(
            policy, _load_json_argument(arguments.action), private_key_pem=key,
            key_id=arguments.key_id, decided_at=arguments.decided_at or utc_now(),
            ttl_seconds=arguments.ttl_seconds,
            require_recovery_preflight=arguments.require_recovery_preflight)
    paths = [arguments.decision, arguments.trusted_keys, arguments.action, arguments.policy]
    if paths.count("-") > 1:
        raise CliUsageError("Only one JSON input may be read from standard input per command.")
    if arguments.policy is not None and arguments.action is None:
        raise CliUsageError("--policy recomputes the evaluation and needs --action.")
    decision = _load_json_argument(arguments.decision)
    trusted = _load_json_argument(arguments.trusted_keys)
    action = _load_json_argument(arguments.action) if arguments.action is not None else None
    recompute_policy = (validate_policy(_load_json_argument(arguments.policy))
                        if arguments.policy is not None else None)
    return verify_authorization(decision, trusted, action=action, policy=recompute_policy,
                                now=arguments.now or utc_now())


def _run_command(arguments: argparse.Namespace) -> dict[str, Any]:
    if arguments.command == "playground":
        if arguments.policy == "-" or arguments.response == "-":
            raise CliUsageError(
                "playground does not read policy or response JSON from standard input."
            )
        from .playground import export_playground, run_playground
        if arguments.export_html is not None:
            if arguments.smoke_test:
                raise CliUsageError("Choose either --smoke-test or --export-html.")
            return export_playground(arguments.export_html, arguments.policy, arguments.response)
        return run_playground(arguments.policy, arguments.response, smoke_test=arguments.smoke_test)
    if arguments.command == "generate-synthetic" and arguments.output == "-":
        raise CliUsageError(
            "generate-synthetic --output writes a file and does not accept '-'."
        )
    if arguments.command in ("authorize", "verify-authorization"):
        return _run_authorization(arguments)
    if arguments.command in ("import-decision-log", "compare-decision-log"):
        return _run_decision_log(arguments)
    if arguments.command in ("joint-roster", "joint-delivery", "joint-advance-evidence", "profile-catalog"):
        members = arguments.member
        joint.validate_names([name for name, _ in members])
        if sum(path == "-" for _, path in members) > 1:
            raise CliUsageError("Only one JSON input may be read from standard input per command.")
        values = {name: _load_json_argument(path) for name, path in members}
        if arguments.command == "profile-catalog":
            return profiles.catalog(values)
        if arguments.command == "joint-advance-evidence":
            return advancement.evidence(values)
        return joint.assemble(arguments.command, values)
    if arguments.command in COMMANDS:
        fields = COMMANDS[arguments.command][0]
        if arguments.command == "merge-suites":
            fields = (*fields, "restore_order")
        if arguments.command == "shard-suite":
            fields = (*fields, "extend_from")
        if sum(getattr(arguments, field) == "-" for field in fields) > 1:
            raise CliUsageError("Only one JSON input may be read from standard input per command.")
        return run_operation(arguments, _load_json_argument)
    if arguments.command == "draft-policy":
        return draft_policy(_load_json_argument(arguments.responses),
                            policy_id=arguments.policy_id, with_notes=arguments.with_notes)
    input_paths = [getattr(arguments, field) for field in
                   ("policy", "response", "candidate", "suite", "receipt", "baseline")
                   if hasattr(arguments, field)]
    if input_paths.count("-") > 1:
        raise CliUsageError(
            "Only one JSON input may be read from standard input per command."
        )

    raw_policy = _load_json_argument(arguments.policy)
    policy = validate_policy(raw_policy)

    if arguments.command == "run-suite":
        return evaluate_suite(policy, _load_json_argument(arguments.suite))
    if arguments.command == "suite-coverage":
        suite = _load_json_argument(arguments.suite)
        if arguments.baseline is None:
            return suite_coverage(policy, suite, min_distinct=arguments.min_distinct)
        previous = _load_json_argument(arguments.baseline)
        if arguments.restore_lost:
            return restore_coverage(policy, suite, previous, restore_distinct=arguments.restore_distinct)
        return compare_coverage(policy, suite, previous, min_distinct=arguments.min_distinct)
    if arguments.command == "compare-policies":
        return compare_policies(policy, _load_json_argument(arguments.candidate),
                                _load_json_argument(arguments.suite))
    if arguments.command == "create-receipt":
        return create_receipt(policy, _load_json_argument(arguments.response))
    if arguments.command == "verify-receipt":
        return verify_receipt(policy, _load_json_argument(arguments.response),
                              _load_json_argument(arguments.receipt))

    if arguments.command == "lint-policy":
        return lint_policy(policy)
    if arguments.command == "explain":
        return explain_response(policy, _load_json_argument(arguments.response))
    if arguments.command == "generate-probes":
        return generate_rule_probes(policy)

    if arguments.command == "validate-policy":
        return {
            "policy_id": policy.policy_id,
            "schema_version": policy.schema_version,
            "valid": True,
        }

    if arguments.command == "evaluate":
        response = _load_json_argument(arguments.response)
        return evaluate_response(policy, response)

    if arguments.command == "check-order":
        response = _load_json_argument(arguments.response)
        return check_order_conformance(policy, response)

    bundle = generate_synthetic_cases(policy)
    return bundle


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line interface and return a process exit code."""

    arguments = None
    try:
        arguments = _parse_arguments(argv)
        _guard_output(arguments)
        result = _run_command(arguments)
        style = getattr(arguments, "format", "json")
        rendered = None
        if style != "json":
            render = render_evaluation if arguments.command == "evaluate" else render_suite
            rendered = render(result, style)
        display = result
        if getattr(arguments, "output", None) is not None:
            if rendered is None:
                write_json(arguments.output, result)
            else:
                write_text(arguments.output, rendered)
                rendered = None
            display = {"output_written": True}
            if arguments.command == "generate-synthetic":
                display["policy_id"] = result["policy_id"]
        try:
            if rendered is None:
                _write_json_stream(sys.stdout, display)
            else:
                _write_text_stream(sys.stdout, rendered)
        except _StreamUnavailable as exc:
            raise JsonOutputError(
                "Unable to write the JSON result to standard output."
            ) from exc
    except _HelpRequested:
        return 0
    except TestbenchError as exc:
        _write_error({"error": _public_error(exc, arguments)})
        return 2
    except (OverflowError, RecursionError, TypeError, ValueError):
        _write_error({
            "error": {
                "code": "INVALID_DATA",
                "message": "Input data could not be processed as strict JSON.",
            }
        })
        return 2

    if arguments.command == "suite-coverage" and arguments.min_distinct is not None and result["underrepresented_reasons"]:
        return 1
    if arguments.command == "suite-coverage" and arguments.fail_on_loss and result["lost_reasons"]:
        return 1
    if arguments.command == "suite-coverage" and (arguments.strict_exit or arguments.strict_reasons):
        outcome_gap = arguments.strict_exit and bool(
            result["unexercised_passes"] or result["unexercised_failures"])
        reason_gap = arguments.strict_reasons and bool(result["rules_missing_reason_codes"])
        return 1 if outcome_gap or reason_gap else 0
    if arguments.command == "compare-witness-gates" and arguments.require_ready and not result["candidate_ready"]:
        return 1
    if getattr(arguments, "strict_exit", False):
        if arguments.command == "migration-expectations" and arguments.by_assertion:
            return 0 if result["no_new_mismatches"] else 1
        if arguments.command in COMMANDS:
            return 0 if result[COMMANDS[arguments.command][2]] else 1
        if arguments.command == "run-suite":
            return 0 if result["matches_expectations"] else 1
        if arguments.command == "compare-policies":
            return 1 if any(case["changed_rule_results"] or case["verdict_changed"]
                           for case in result["cases"]) else 0
        if arguments.command in ("verify-receipt", "verify-authorization"):
            return 0 if result["verified"] else 1
        if arguments.command == "authorize":
            return 0 if result["allow"] is True else 1
        if arguments.command == "compare-decision-log":
            return 0 if result["agrees"] else 1
        if arguments.command == "lint-policy":
            return 1 if result["has_conflicts"] else 0
        if arguments.command == "explain":
            return 0 if result["evaluation"]["passed"] else 1
        if arguments.command == "evaluate":
            return 0 if result.get("passed") is True else 1
        if arguments.command == "check-order":
            return 0 if result.get("conforms_within_coverage") is True else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
