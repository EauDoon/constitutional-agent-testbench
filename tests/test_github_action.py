"""The composite action must pass, fail and refuse exactly as documented."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
RELEASE = EXAMPLES / "release-approval"
DEFAULTS = {"POLICY": "", "RESPONSE": "", "SUITE": "", "PROVE_RULES": "false", "JUNIT": "", "STRICT": "true"}


class GitHubActionTests(unittest.TestCase):
    def _run(self, *, wrapper=(), **inputs):
        with tempfile.TemporaryDirectory() as folder:
            summary, output = Path(folder) / "summary", Path(folder) / "output"
            environment = dict(os.environ, GITHUB_STEP_SUMMARY=str(summary), GITHUB_OUTPUT=str(output),
                               **{f"TESTBENCH_{key}": str(value) for key, value in (DEFAULTS | inputs).items()})
            done = subprocess.run([sys.executable, "-I", *wrapper, str(ROOT / "scripts" / "github_action.py")],
                                  env=environment, capture_output=True, encoding="utf-8", timeout=60, check=False)
            self.assertEqual(done.stderr, "")
            passed = re.fullmatch(r"passed=(true|false)\n", output.read_text("utf-8")).group(1)
            return done.returncode, passed, done.stdout, summary.read_text("utf-8") if summary.exists() else ""

    def test_passing_checks(self):
        code, passed, log, summary = self._run(
            POLICY=EXAMPLES / "policy.json", RESPONSE=EXAMPLES / "passing-response.json",
            SUITE=EXAMPLES / "regression-suite.json")
        self.assertEqual((code, passed), (0, "true"))
        self.assertNotIn("::error", log)
        self.assertIn("### PASS public-example-policy: 5 rules checked", summary)
        self.assertIn("### PASS public-example-policy: 3 cases matched the expected result", summary)

    def test_failing_response_fails_the_step_unless_strict_is_off(self):
        failing = {"POLICY": EXAMPLES / "policy.json", "RESPONSE": EXAMPLES / "failing-response.json"}
        code, passed, log, summary = self._run(**failing)
        self.assertEqual((code, passed), (1, "false"))
        self.assertIn("::error file=", log)
        self.assertIn("### FAIL public-example-policy", summary)
        self.assertEqual(self._run(**failing, STRICT="false")[:2], (0, "false"))

    def test_prove_rules_needs_a_case_for_each_rule_alone(self):
        self.assertEqual(self._run(POLICY=RELEASE / "policy-after.json", SUITE=RELEASE / "suite-after.json",
                                   PROVE_RULES="true")[:2], (0, "true"))
        code, passed, _, summary = self._run(POLICY=EXAMPLES / "policy.json", PROVE_RULES="true",
                                             SUITE=EXAMPLES / "regression-suite.json")
        self.assertEqual((code, passed), (1, "false"))
        self.assertIn("- No case is rejected by this rule alone: `actions-empty`", summary)

    def test_junit_joins_both_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "out" / "report.xml"
            self._run(POLICY=EXAMPLES / "policy.json", RESPONSE=EXAMPLES / "failing-response.json",
                      SUITE=EXAMPLES / "regression-suite.json", JUNIT=report)
            root = ElementTree.parse(report).getroot()
            self.assertEqual([suite.get("tests") for suite in root], ["5", "3"])

    def test_unusable_inputs_fail_even_without_strict(self):
        with tempfile.TemporaryDirectory() as folder:
            broken = Path(folder) / "broken, 100%.json"
            broken.write_text('{\n"a" 1}', encoding="utf-8")
            policy = EXAMPLES / "policy.json"
            for inputs, expected in (
                ({"POLICY": broken, "RESPONSE": policy}, r"broken%2C 100%25\.json,line=2::policy: "),
                ({"POLICY": EXAMPLES / "passing-response.json", "RESPONSE": policy}, r"passing-response\.json::policy: "),
                ({"POLICY": policy, "SUITE": policy}, r"policy\.json::suite: "),
                ({"POLICY": policy}, "::error::INVALID_ACTION_INPUT: Give response, suite or both."),
                ({"RESPONSE": policy}, "policy is required"),
                ({"POLICY": policy, "RESPONSE": policy, "PROVE_RULES": "true"}, "prove-rules needs a suite"),
                ({"POLICY": policy, "RESPONSE": policy, "PROVE_RULES": "yes"}, "prove-rules must be true or false"),
                ({"POLICY": policy, "RESPONSE": broken, "JUNIT": broken}, "junit must not overwrite"),
            ):
                with self.subTest(inputs=inputs):
                    code, passed, log, _ = self._run(**({"STRICT": "false"} | inputs))
                    self.assertEqual((code, passed), (2, "false"))
                    self.assertRegex(log, expected)
            self.assertEqual(broken.read_text("utf-8"), '{\n"a" 1}')

    def test_a_legacy_code_page_cannot_break_the_report(self):
        # Isolated mode ignores PYTHONIOENCODING, so set the stream the way a Windows runner has it.
        start = ("import runpy, sys; sys.stdout.reconfigure(encoding='cp1252'); "
                 "runpy.run_path(sys.argv[1], run_name='__main__')")
        with tempfile.TemporaryDirectory() as folder:
            response = Path(folder) / "\u7b56\u7565.json"
            response.write_text("{}", encoding="utf-8")
            code, passed, log, summary = self._run(wrapper=("-c", start), STRICT="false", RESPONSE=response,
                                                   POLICY=EXAMPLES / "policy.json")
        self.assertEqual((code, passed), (0, "false"))
        self.assertIn("\u7b56\u7565.json::FAIL", log)
        self.assertIn("### FAIL", summary)

    def test_action_metadata_matches_the_script(self):
        action = (ROOT / "action.yml").read_text("utf-8")
        self.assertEqual({name: f"${{{{ inputs.{name.lower().replace('_', '-')} }}}}" for name in DEFAULTS},
                         dict(re.findall(r"TESTBENCH_([A-Z_]+): (.+)", action)))
        # A path that reaches the shell as text could run as code.
        self.assertNotIn("${{", action.partition("      run: |")[2])


if __name__ == "__main__":
    unittest.main()
