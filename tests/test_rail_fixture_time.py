"""Live interop fixtures must remain fresh without rewriting the offline examples."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.rail_interop import fresh_demo_proposal, RAIL_EXAMPLES


class RailFixtureTimeTests(unittest.TestCase):
    def test_future_run_only_changes_times_and_preserves_the_original_window(self):
        template = RAIL_EXAMPLES / "refund-proposal.json"
        original = template.read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            path = fresh_demo_proposal(template, Path(directory) / "copy.json",
                                       datetime(2031, 12, 31, 23, 59, 59, tzinfo=timezone.utc))
            actual = json.loads(path.read_text(encoding="utf-8"))
        expected = json.loads(original)
        expected.update(requested_at="2031-12-31T23:59:59.000Z", expires_at="2032-01-01T00:01:59.000Z")
        self.assertEqual(actual, expected)
        self.assertEqual(template.read_bytes(), original)
