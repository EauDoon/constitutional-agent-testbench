"""The reference pages must name exactly what the code accepts and reports."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from constitutional_agent_testbench import validate_policy
from constitutional_agent_testbench.decision_log import DECISION_LOG_FORMATS
from constitutional_agent_testbench.evaluator import REASON_CODES
from constitutional_agent_testbench.policy import (
    COMPARE_OPERATORS,
    JSON_TYPE_NAMES,
    RULE_KINDS_BY_SCHEMA_VERSION,
    SUPPORTED_RULE_KINDS,
)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PRECEDENCE = ROOT / "src" / "constitutional_agent_testbench" / "precedence.py"


def _section(text: str, heading: str) -> str:
    return re.split(r"^#{2,3} ", text.split(f"{heading}\n", 1)[1], maxsplit=1, flags=re.M)[0]


def _first_column(section: str) -> list[str]:
    return re.findall(r"^\| `([^`]+)` \|", section, flags=re.M)


class PolicyReferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = (DOCS / "POLICY.md").read_text(encoding="utf-8")

    def test_every_rule_kind_has_one_row(self) -> None:
        kinds = _first_column(_section(self.text, "## Rule kinds"))
        self.assertEqual(sorted(kinds), sorted(SUPPORTED_RULE_KINDS))

    def test_each_version_lists_the_kinds_it_adds(self) -> None:
        section = _section(self.text, "## Which schema version to use")
        self.assertEqual(_first_column(section), list(RULE_KINDS_BY_SCHEMA_VERSION))
        known: frozenset[str] = frozenset()
        for version, kinds in RULE_KINDS_BY_SCHEMA_VERSION.items():
            row = next(line for line in section.splitlines()
                       if line.startswith(f"| `{version}` |"))
            named = set(re.findall(r"`([a-z_]+)`", row)) - {"when"}
            self.assertEqual(named, set(kinds - known), version)
            known = kinds

    def test_reason_codes_types_and_operators_are_listed(self) -> None:
        for name in (*REASON_CODES, *JSON_TYPE_NAMES, *COMPARE_OPERATORS):
            self.assertIn(f"`{name}`", self.text)

    def test_every_json_example_is_valid(self) -> None:
        checked = 0
        for block in re.findall(r"```json\n(.*?)```", self.text, flags=re.S):
            if block.startswith('"when"'):
                rule = {"rule_id": "guarded", "kind": "required_field", "path": "summary",
                        **json.loads("{" + block + "}")}
            else:
                rule = json.loads(block)
            policy = rule if "rules" in rule else {
                "schema_version": "1.2", "policy_id": "documented", "rules": [rule]}
            validate_policy(policy)
            checked += 1
        self.assertEqual(checked, 4)


class CommandReferenceTests(unittest.TestCase):
    def test_every_decision_log_format_has_a_row(self) -> None:
        text = (DOCS / "DECISION-LOGS.md").read_text(encoding="utf-8")
        self.assertEqual(sorted(_first_column(text)), sorted(DECISION_LOG_FORMATS))

    def test_every_rule_order_status_has_a_row(self) -> None:
        text = (DOCS / "RULE-ORDER.md").read_text(encoding="utf-8")
        source = PRECEDENCE.read_text(encoding="utf-8")
        statuses = set(re.findall(r'(?:status = |"status": )"([A-Z_]+)"', source))
        self.assertEqual(sorted(_first_column(text)), sorted(statuses))


if __name__ == "__main__":
    unittest.main()
