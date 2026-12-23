"""Public API for Constitutional Agent Testbench."""

from ._version import __version__ as __version__
from .evaluator import (
    EvaluationInputError,
    EvaluationResult,
    RuleResult,
    evaluate_response,
)
from .policy import Policy, PolicyValidationError, Rule, validate_policy
from .precedence import (
    OrderCheckTooLargeError,
    PrecedenceTraceError,
    check_order_conformance,
)
from .synthetic import SyntheticGenerationError, generate_synthetic_cases
from .authoring import AuthoringLimitError, lint_policy
from .drafting import draft_policy
from .explain import explain_response
from .suite import SuiteInputError, evaluate_suite, validate_suite
from .coverage import suite_coverage
from .compare import compare_policies
from .probes import generate_rule_probes
from .receipt import ReceiptInputError, create_receipt, verify_receipt
from .inspection import inspect_policy, inspect_suite
from .workflow import WorkflowInputError
from .curation import merge_suites, select_suite, select_changes, select_conflicts, reduce_suite
from .triage import triage_suite
from .corpus_receipt import create_suite_receipt, verify_suite_receipt
from .replay import create_replay_bundle, replay_bundle
from .authorization import (AuthorizationInputError, SigningUnavailableError, attach_signature,
                            authorization_signing_input, build_authorization,
                            create_authorization, rail_canonical_json, rail_digest,
                            sign_authorization, trusted_authorizers, verify_authorization)
from .decision_log import (DecisionLogInputError, compare_decision_log, import_decision_log,
                           normalize_decision_log, parse_decision_log_text)

from .suite import validate_suite_report
from .curation import capture_assertions, shard_suite, select_outcomes, deduplicate_suite, import_responses
from .inspection import diff_suites, audit_assertions
from .compare import migration_expectations, select_regressions
from .triage import check_suite

from .witness import (
    compare_witness_gates, compare_witnesses, witness_comparison_suite, witness_gate,
    witness_gate_suite, witness_map, witness_subset,
)
from .rendering import render_evaluation, render_suite

__all__ = [
    "compare_witness_gates", "compare_witnesses", "witness_comparison_suite", "witness_gate", "witness_gate_suite", "witness_map", "witness_subset",
    "DecisionLogInputError",
    "compare_decision_log",
    "import_decision_log",
    "normalize_decision_log",
    "parse_decision_log_text",
    "AuthorizationInputError",
    "SigningUnavailableError",
    "attach_signature",
    "authorization_signing_input",
    "build_authorization",
    "create_authorization",
    "rail_canonical_json",
    "rail_digest",
    "sign_authorization",
    "trusted_authorizers",
    "verify_authorization",
    "import_responses",
    "check_suite",
    "migration_expectations",
    "audit_assertions",
    "deduplicate_suite",
    "select_outcomes",
    "shard_suite",
    "diff_suites",
    "capture_assertions",
    "validate_suite_report",
    "inspect_policy",
    "inspect_suite",
    "merge_suites",
    "select_suite",
    "select_changes",
    "select_conflicts",
    "select_regressions",
    "triage_suite",
    "reduce_suite",
    "create_suite_receipt",
    "verify_suite_receipt",
    "create_replay_bundle",
    "replay_bundle",
    "WorkflowInputError",
    "AuthoringLimitError",
    "SuiteInputError",
    "ReceiptInputError",
    "lint_policy",
    "draft_policy",
    "render_evaluation",
    "render_suite",
    "explain_response",
    "evaluate_suite",
    "validate_suite",
    "suite_coverage",
    "compare_policies",
    "generate_rule_probes",
    "create_receipt",
    "verify_receipt",
    "EvaluationInputError",
    "EvaluationResult",
    "OrderCheckTooLargeError",
    "Policy",
    "PolicyValidationError",
    "PrecedenceTraceError",
    "Rule",
    "RuleResult",
    "SyntheticGenerationError",
    "check_order_conformance",
    "evaluate_response",
    "generate_synthetic_cases",
    "validate_policy",
]
