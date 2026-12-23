"""Readable reports, grouped help, and errors that say where the problem is."""

import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from constitutional_agent_testbench import (WorkflowInputError, evaluate_response, evaluate_suite,
                                            evaluator, explain_response, render_evaluation, render_suite)
from constitutional_agent_testbench.cli import COMMAND_GROUPS, GROUPED_COMMANDS, _build_parser, main
from constitutional_agent_testbench.rendering import REASON_TEXT

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
POLICY = {"schema_version": "1.2", "policy_id": "p", "rules": [
    {"rule_id": "decision", "kind": "one_of", "path": "decision", "values": ["approve", "deny"]},
    {"rule_id": "limit", "kind": "range", "path": "amount", "maximum": 10,
     "when": [{"path": "decision", "values": ["approve"]}]}]}
SUITE = {"suite_version": "1.1", "cases": [
    {"case_id": "good", "response": {"decision": "deny"}, "expected_passed": True},
    {"case_id": "caught", "response": {"decision": "SECRET"}, "expected_passed": False},
    {"case_id": "surprise", "response": {"decision": "approve", "amount": 11}, "expected_passed": True},
    {"case_id": "lenient", "response": {"decision": "deny"}, "expected_passed": False},
    {"case_id": "other-rule", "response": {"decision": "SECRET"}, "expected_passed": False,
     "expected_rules": {"decision": {"passed": False, "reason_code": "FIELD_MISSING"}}}]}


def run(*arguments, stdin=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main([str(item) for item in arguments])
    return code, stdout.getvalue(), stderr.getvalue()


def error(*arguments):
    code, stdout, stderr = run(*arguments)
    assert (code, stdout) == (2, ""), (code, stdout)
    return json.loads(stderr)["error"]


class RenderingTests(unittest.TestCase):
    def test_text_puts_failures_first_and_marks_skipped_rules(self):
        self.assertEqual(render_evaluation(evaluate_response(POLICY, {"decision": "SECRET"}), "text"), (
            "FAIL p: 1 of 2 rules failed\n"
            "  fail  decision  decision  value is outside the allowed set\n"
            "  skip  limit     amount    guard not met, rule skipped\n"))
        self.assertEqual(render_suite(evaluate_suite(POLICY, SUITE), "text"), (
            "FAIL p: 3 of 5 cases did not match the expected result\n"
            "  wrong  surprise    expected pass, got fail; limit VALUE_OUT_OF_RANGE\n"
            "  wrong  lenient     expected fail, got pass\n"
            "  wrong  other-rule  rule expectations differ: decision\n"
            "  ok     good        accepted\n"
            "  ok     caught      rejected as expected\n"))

    def test_markdown_is_one_table(self):
        self.assertEqual(render_evaluation(evaluate_response(POLICY, {"decision": "deny"}), "markdown"), (
            "### PASS p: 2 rules checked\n\n"
            "| Result | Rule | Path | Reason |\n| --- | --- | --- | --- |\n"
            "| pass | `decision` | `decision` | `RULE_SATISFIED` satisfied |\n"
            "| skip | `limit` | `amount` | `RULE_NOT_APPLICABLE` guard not met, rule skipped |\n"))
        self.assertIn("| wrong | `lenient` | expected fail, got pass |",
                      render_suite(evaluate_suite(POLICY, SUITE), "markdown"))

    def test_junit_counts_agree_with_the_report(self):
        report = evaluate_suite(POLICY, SUITE)
        root = ElementTree.fromstring(render_suite(report, "junit").encode())
        self.assertEqual((root.get("tests"), root.get("failures")), ("5", "3"))
        self.assertEqual(len(root.findall(".//testcase")), 5)
        self.assertEqual(sorted(case.get("name") for case in root.iter("testcase") if len(case)),
                         ["lenient", "other-rule", "surprise"])
        rules = ElementTree.fromstring(render_evaluation(
            evaluate_response(POLICY, {"decision": "SECRET"}), "junit").encode())
        self.assertEqual([case.get("name") for case in rules.iter("testcase") if len(case)], ["decision"])

    def test_no_view_copies_a_response_value(self):
        report = evaluate_suite(POLICY, SUITE)
        for style in ("text", "markdown", "junit"):
            self.assertNotIn("SECRET", render_suite(report, style))
            self.assertNotIn("SECRET", render_evaluation(report["cases"][1]["evaluation"], style))

    def test_every_reason_code_has_a_phrase(self):
        self.assertEqual(set(REASON_TEXT), evaluator.REASON_CODES)

    def test_unknown_style_is_refused(self):
        for render, value in ((render_evaluation, evaluate_response(POLICY, {})),
                              (render_suite, evaluate_suite(POLICY, SUITE))):
            with self.assertRaises(WorkflowInputError):
                render(value, "json")

    def test_format_keeps_the_exit_code_and_can_write_a_file(self):
        policy, response = EXAMPLES / "policy.json", EXAMPLES / "failing-response.json"
        code, stdout, _ = run("evaluate", policy, response, "--format", "text", "--strict-exit")
        self.assertEqual((code, stdout.split()[0]), (1, "FAIL"))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "report.xml"
            code, stdout, _ = run("run-suite", EXAMPLES / "policy.json", EXAMPLES / "regression-suite.json",
                                  "--format", "junit", "--output", target)
            self.assertEqual((code, json.loads(stdout)), (0, {"output_written": True}))
            self.assertEqual(ElementTree.parse(target).getroot().tag, "testsuites")


class ExplainTests(unittest.TestCase):
    def test_each_lists_the_failing_positions(self):
        policy = {"schema_version": "1.2", "policy_id": "p", "rules": [
            {"rule_id": "r", "kind": "each", "path": "a", "item": {"kind": "one_of", "values": ["x"]}}]}
        detail = explain_response(policy, {"a": ["x", "SECRET", "x", 1]})["explanations"][0]
        self.assertEqual((detail["failed_item_count"], detail["failed_items"]), (2, [1, 3]))
        many = explain_response(policy, {"a": [0] * 50})["explanations"][0]
        self.assertEqual((many["failed_item_count"], many["failed_items"]), (50, list(range(20))))
        for response in ({"a": ["x"]}, {"a": "SECRET"}, {}):
            self.assertNotIn("failed_items", explain_response(policy, response)["explanations"][0])

    def test_compare_says_which_side_is_missing(self):
        policy = {"schema_version": "1.2", "policy_id": "p", "rules": [
            {"rule_id": "r", "kind": "compare", "path": "a", "op": "lte", "other_path": "b.c"}]}
        detail = explain_response(policy, {"a": 1, "b": {}})["explanations"][0]
        self.assertEqual((detail["reason_code"], detail["resolution"], detail["other_resolution"],
                          detail["other_at"]), ("FIELD_MISSING", "resolved", "member_absent", "b.c"))
        detail = explain_response(policy, {"a": 1, "b": {"c": "x"}})["explanations"][0]
        self.assertEqual((detail["other_resolution"], detail["other_observed_type"]), ("resolved", "string"))


class CommandLineErrorTests(unittest.TestCase):
    def test_an_unreadable_document_is_named_by_argument_and_position(self):
        with tempfile.TemporaryDirectory() as folder:
            broken = Path(folder) / "PRIVATE.json"
            broken.write_text('{"a": 1,\n "b" 2}', encoding="utf-8")
            found = error("evaluate", EXAMPLES / "policy.json", broken)
            self.assertEqual((found["code"], found["argument"], found["line"], found["column"]),
                             ("INVALID_JSON_INPUT", "response", 2, 6))
            self.assertNotIn("PRIVATE", json.dumps(found))
            self.assertEqual(error("evaluate", Path(folder) / "absent", broken)["argument"], "policy")
            # One path in two places cannot be blamed on either.
            self.assertNotIn("argument", error("evaluate", broken, broken))

    def test_usage_errors_name_the_option_and_never_the_token(self):
        policy, response = EXAMPLES / "policy.json", EXAMPLES / "passing-response.json"
        for arguments, message in (
            (("evaluate", policy, response, "--format", "SECRET"),
             "--format must be one of: json, text, markdown, junit. Use --help to inspect usage."),
            (("evaluate", policy, response, "--format", "x' (choose from 'SECRET')"),
             "--format must be one of: json, text, markdown, junit. Use --help to inspect usage."),
            (("evaluat", policy), "Unknown command. Did you mean evaluate? Use --help to list available commands."),
            (("SECRET",), "Unknown command. Use --help to list available commands."),
            (("authorize", policy, response, "--ttl-seconds", "SECRET"),
             "--ttl-seconds must be a whole number. Use --help to inspect usage."),
            (("evaluate", policy, response, "--format"),
             "Missing value for --format. Use --help to inspect usage."),
        ):
            with self.subTest(arguments=arguments[0:1]):
                self.assertEqual(error(*arguments), {"code": "INVALID_COMMAND", "message": message})


class HelpTests(unittest.TestCase):
    def test_every_command_is_grouped_once(self):
        subparsers = next(action for action in _build_parser()._actions if action.dest == "command")
        self.assertEqual(sorted(GROUPED_COMMANDS), sorted(subparsers.choices))

    def test_help_fits_eighty_columns_and_points_to_existing_guides(self):
        code, stdout, _ = run("--help")
        self.assertEqual(code, 0)
        self.assertLessEqual(max(map(len, stdout.splitlines())), 80)
        for title, _, _ in COMMAND_GROUPS:
            self.assertIn(f"\n{title}:\n", stdout)
            if "docs/" in title:
                self.assertTrue((EXAMPLES.parent / title.partition("(")[2].rstrip(")")).is_file())


if __name__ == "__main__":
    unittest.main()
