"""The browser playground must agree with the Python evaluator and stay offline."""

import base64
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from constitutional_agent_testbench.cli import main
from constitutional_agent_testbench.common import (MAX_JSON_INPUT_BYTES, TestbenchError, canonical_json,
                                                   load_json_stream, parse_json_text)
from constitutional_agent_testbench.evaluator import evaluate_response
from constitutional_agent_testbench.playground import playground_html
from constitutional_agent_testbench.policy import validate_policy
from constitutional_agent_testbench.suite import evaluate_suite
from constitutional_agent_testbench.witness import witness_map

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
NODE = shutil.which("node")

RUNNER = """
const vm = require("node:vm"), fs = require("node:fs");
const {engine, vectors} = JSON.parse(fs.readFileSync(0, "utf8"));
const context = vm.createContext({TextEncoder, TextDecoder});
const T = vm.runInContext(engine + ";Testbench", context);
const attempt = work => {
  try { return work(); } catch (error) {
    if (!(error instanceof T.InputError)) throw error;
    const {line, column, why, ...rest} = error.toJSON();
    return {error: rest};
  }
};
const results = vectors.map(({policy, response, suite, bytes}) => attempt(() => {
  if (bytes !== undefined) return {text: T.documentText(T.parse(T.decode(Buffer.from(bytes, "base64"))).value)};
  const rules = T.validatePolicy(T.parse(policy).value);
  if (suite === undefined) return T.evaluate(rules, T.parse(response).value);
  const report = T.evaluateSuite(rules, T.parse(suite).value);
  return {report, witnesses: T.witnesses(report)};
}));
process.stdout.write(JSON.stringify(results));
"""

#: Literals whose JSON spelling decides equality, type or ordering.
LITERALS = ("0", "-0", "-0.0", "0.0", "1", "1.0", "1e0", "1E2", "100", "100.0", "1e16", "1e15",
            "0.0001", "0.00001", "1.5e-7", "9007199254740993", "9007199254740992.0", "-3", "2.5",
            "123456789012345678901234567890", "1.7976931348623157e308", "5e-324", "true", "false",
            "null", '""', '"a"', '"b"', '"\\u00e9"', '"é"', '"\\ud83d\\ude00"', '"😀"', '"￿"',
            '"\\u0000"', '"a\\/b"', "[]", "{}", "[0]", '["a","b"]', '{"b":1,"a":[true]}',
            '{"a":[true],"b":1}', '{"b":1}', '[{"b":1},{"b":"a"}]', '[1,1.0,"a"]')
BROKEN = ("", " ", "{", "[1,]", '{"a":1,}', '{"a" 1}', "01", "1.", ".5", "+1", "NaN", "Infinity",
          "1e999", "'a'", '"\\x"', '"\\ud83d"', '"\n"', "[1] 2", '{"a":1,"a":2}', "tru", "\ufeff{}",
          "\u00a0{}", "9" * 4301, "[" * 40 + "]" * 40, '"\\u12g4"', "{,}", "nul", "-", "// x\n{}")
PATHS = ("a", "b", "a.b", "b.a", "c", "a.b.c")


def _value(rng, depth=0):
    if depth < 3 and rng.random() < 0.3:
        items = [_value(rng, depth + 1) for _ in range(rng.randint(0, 3))]
        if rng.random() < 0.5:
            return "[" + ", ".join(items) + "]"
        return "{" + ", ".join(f'"{key}": {item}' for key, item in zip("abc", items)) + "}"
    return rng.choice(LITERALS)


def _response(rng):
    members = [f'"{key}": {_value(rng)}' for key in "abc" if rng.random() < 0.85]
    return "{" + ",\n ".join(members) + "}"


def _constraint(rng, kind):
    if kind == "equals":
        return [f'"value": {_value(rng)}']
    if kind == "one_of":
        return [f'"values": [{", ".join(rng.sample(LITERALS, rng.randint(0, 5)))}]']
    if kind == "type":
        names = rng.sample(["array", "boolean", "integer", "null", "number", "object", "string", "text"],
                           rng.randint(0, 3))
        return [f'"types": {json.dumps(names)}']
    if kind in ("range", "length"):
        return [f'"{name}": {rng.choice(LITERALS[:20])}' for name in ("minimum", "maximum")
                if rng.random() < 0.7]
    if kind == "compare":
        return [f'"op": "{rng.choice(["eq", "ne", "lt", "lte", "gt", "gte", "in"])}"',
                f'"other_path": "{rng.choice(PATHS)}"']
    if kind == "each":
        inner = rng.choice(["required_field", "equals", "one_of", "type", "range", "length", "false",
                            "empty_list", "compare"])
        path = [f'"path": "{rng.choice(PATHS)}"'] if rng.random() < 0.4 else []
        return ['"item": {' + ", ".join([f'"kind": "{inner}"', *path, *_constraint(rng, inner)]) + "}"]
    return []


def _policy(rng):
    version = rng.choice(["1.0", "1.1", "1.2", "1.2", "1.2"])
    kinds = ["required_field", "equals", "one_of", "false", "empty_list"]
    if version != "1.0" or rng.random() < 0.05:
        kinds += ["type", "range", "length", "range", "length"]
    if version == "1.2" or rng.random() < 0.05:
        kinds += ["compare", "each", "compare", "each"]
    rules = []
    for index in range(rng.randint(1, 4)):
        kind = rng.choice(kinds)
        fields = [f'"rule_id": "r{index if rng.random() < 0.98 else 0}"', f'"kind": "{kind}"',
                  f'"path": "{rng.choice(PATHS) if rng.random() < 0.98 else "a..b"}"', *_constraint(rng, kind)]
        if version == "1.2" and rng.random() < 0.3:
            fields.append(f'"when": [{{"path": "{rng.choice(PATHS)}", "values": [{rng.choice(LITERALS)}]}}]')
        if rng.random() < 0.02:
            fields.append('"extra": 1')
        rng.shuffle(fields)
        rules.append("{" + ", ".join(fields) + "}")
    return f'{{"schema_version": "{version}", "policy_id": "p", "rules": [{", ".join(rules)}]}}'


def _suite(rng):
    asserted = rng.random() < 0.5
    cases = []
    for index in range(rng.randint(1, 5)):
        fields = [f'"case_id": "c{index if rng.random() < 0.98 else 0}"', f'"response": {_response(rng)}',
                  f'"expected_passed": {rng.choice(["true", "false"])}']
        if asserted and rng.random() < 0.7:
            code = rng.choice(["RULE_SATISFIED", "FIELD_MISSING", "RULE_NOT_APPLICABLE", "VALUE_NOT_EQUAL"])
            passed = code.startswith("RULE") if rng.random() < 0.97 else True
            fields.append(f'"expected_rules": {{"r0": {{"passed": {json.dumps(passed)}, "reason_code": "{code}"}}}}')
        cases.append("{" + ", ".join(fields) + "}")
    return f'{{"suite_version": "{"1.1" if asserted else "1.0"}", "cases": [{", ".join(cases)}]}}'


def _vectors():
    rng = random.Random(20261223)
    simple = '{"schema_version": "1.0", "policy_id": "p", "rules": [{"rule_id": "r", "kind": "required_field", "path": "a"}]}'
    vectors = [{"policy": simple, "response": text} for text in (*BROKEN, *LITERALS)]
    vectors += [{"policy": text, "response": "{}"} for text in (*BROKEN, *LITERALS)]
    # Every literal against every other, as an equality and as an ordering.
    for left in LITERALS:
        for op in ("equals", "lte", "gt"):
            for right in LITERALS:
                rule = (f'"kind": "equals", "value": {right}' if op == "equals"
                        else f'"kind": "compare", "op": "{op}", "other_path": "b"')
                vectors.append({"policy": '{"schema_version": "1.2", "policy_id": "p", "rules": [{"rule_id": "r", '
                                          f'"path": "a", {rule}}}]}}', "response": f'{{"a": {left}, "b": {right}}}'})
    vectors += [{"policy": _policy(rng), "response": _response(rng)} for _ in range(4000)]
    vectors += [{"policy": _policy(rng), "suite": _suite(rng)} for _ in range(1500)]
    for policy, response in (("policy", "failing-response"), ("typed-policy", "typed-failing-response"),
                             ("conditional-policy", "conditional-failing-response"),
                             ("rail/refund-policy", "rail/refund-proposal-over-limit")):
        vectors.append({key: (EXAMPLES / f"{name}.json").read_text("utf-8")
                        for key, name in (("policy", policy), ("response", response))})
    vectors.append({"policy": (EXAMPLES / "release-approval/policy-after.json").read_text("utf-8"),
                    "suite": (EXAMPLES / "release-approval/suite-before.json").read_text("utf-8")})
    # Whole files, as "Open files" reads them. The last response is small as text and too large once canonical.
    vectors += [{"bytes": base64.b64encode(data).decode()} for data in (
        b'{"a": 1}', b'\xef\xbb\xbf{"a": 1}', b'{"a": "\xff"}', '{"a": 1}'.encode("utf-16"), b'{"a": "\xc3\xa9"}',
        # Indented, this one would pass the input limit, so the page saves it compact.
        json.dumps({"a": [[[0] * 100] * 100] * 9}).encode())]
    vectors.append({"policy": simple, "response": '{"a": [' + ",".join(["1e15"] * 60000) + "]}"})
    return vectors


def _expected(vector):
    try:
        if "bytes" in vector:
            document = load_json_stream(io.BytesIO(base64.b64decode(vector["bytes"])))
            text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
            return {"text": text if len(text.encode()) <= MAX_JSON_INPUT_BYTES else canonical_json(document)}
        policy = validate_policy(parse_json_text(vector["policy"]))
        if "suite" not in vector:
            return evaluate_response(policy, parse_json_text(vector["response"]))
        suite = parse_json_text(vector["suite"])
        return {"report": evaluate_suite(policy, suite), "witnesses": witness_map(policy, suite)["rules"]}
    except TestbenchError as exc:
        error = exc.public_error()
        return {"error": {key: value for key, value in error.items() if key not in ("line", "column")}}


class EngineParityTests(unittest.TestCase):
    def test_browser_engine_reports_equal_the_python_reports(self):
        if NODE is None:
            if os.environ.get("CI"):
                self.fail("CI must provide Node.js, or the browser engine goes unchecked.")
            self.skipTest("Node.js is not installed")
        engine = re.search(r'<script id="engine">\n(.*?)\n</script>', playground_html(), re.DOTALL).group(1)
        vectors = _vectors()
        completed = subprocess.run([NODE, "-e", RUNNER], input=json.dumps({"engine": engine, "vectors": vectors}),
                                   capture_output=True, encoding="utf-8", check=False)
        self.assertEqual((completed.returncode, completed.stderr), (0, ""))
        actual = json.loads(completed.stdout)
        expected = [_expected(vector) for vector in vectors]
        for vector, left, right in zip(vectors, actual, expected, strict=True):
            self.assertEqual(left, right, vector)
        # The generator must keep reaching accepted input, or parity proves little.
        evaluated = [item for item in expected if "error" not in item]
        self.assertGreater(len(evaluated), 5000)
        codes = {row["reason_code"] for item in evaluated for row in item.get("rule_results", ())}
        self.assertEqual(len(codes), 12)


class PageTests(unittest.TestCase):
    def test_checked_in_pages_are_current(self):
        subprocess.run([sys.executable, str(ROOT / "scripts" / "refresh_playground.py"), "--check"], check=True)

    def test_page_cannot_reach_the_network(self):
        page = playground_html()
        self.assertIn("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'", page)
        self.assertIsNone(re.search(r"<(?:script|img|iframe|link)[^>]*(?:src|href)=", page))
        for call in ("fetch(", "XMLHttpRequest", "WebSocket", "localStorage", "sessionStorage", "innerHTML"):
            self.assertNotIn(call, page)

    def _call(self, *arguments):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main([str(item) for item in arguments])
        return code, json.loads(stdout.getvalue() or stderr.getvalue())

    def test_export_embeds_documents_without_ending_the_script(self):
        with tempfile.TemporaryDirectory() as folder:
            response = Path(folder) / "response.json"
            response.write_text('{"decision": "</script><b>", "count": 1.0}', encoding="utf-8")
            page = Path(folder) / "out" / "page.html"
            code, report = self._call("playground", EXAMPLES / "policy.json", response, "--export-html", page)
            self.assertEqual((code, report), (0, {"documents_embedded": True, "offline": True, "output_written": True}))
            text = page.read_text(encoding="utf-8")
            embedded = re.search(r'<script id="initial" type="application/json">(.*?)</script>', text).group(1)
            self.assertNotIn("<", embedded)
            documents = json.loads(embedded)
            self.assertEqual(documents["response"], response.read_text(encoding="utf-8"))
            self.assertEqual(documents["policy"], (EXAMPLES / "policy.json").read_text(encoding="utf-8"))

    def test_export_without_documents_is_the_packaged_page(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "page.html"
            code, report = self._call("playground", "--export-html", page)
            self.assertEqual((code, report["documents_embedded"]), (0, False))
            self.assertEqual(page.read_text(encoding="utf-8"), playground_html())

    def test_export_refuses_unsafe_or_invalid_requests(self):
        with tempfile.TemporaryDirectory() as folder:
            policy = Path(folder) / "policy.json"
            original = (EXAMPLES / "policy.json").read_text(encoding="utf-8")
            policy.write_text(original, encoding="utf-8")
            page = Path(folder) / "page.html"
            for arguments, code in (
                (("playground", policy, "--export-html", policy), "JSON_OUTPUT_ERROR"),
                (("playground", "--export-html", "-"), "JSON_OUTPUT_ERROR"),
                (("playground", "--export-html", ""), "JSON_OUTPUT_ERROR"),
                (("playground", "--smoke-test", "--export-html", page), "INVALID_COMMAND"),
                (("playground", EXAMPLES / "passing-response.json", "--export-html", page), "INVALID_POLICY"),
            ):
                with self.subTest(arguments=arguments):
                    status, report = self._call(*arguments)
                    self.assertEqual((status, report["error"]["code"]), (2, code))
            self.assertEqual(policy.read_text(encoding="utf-8"), original)
            self.assertFalse(page.exists())


if __name__ == "__main__":
    unittest.main()
