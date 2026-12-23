"""Run corpus preparation, review, regression selection and replay through the CLI."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from constitutional_agent_testbench.cli import main
from test_corpus import policy, suite


class CorpusAuthoringCliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.policy = self.save("policy.json", policy())
        self.suite = self.save("suite.json", suite())

    def save(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def call(self, *arguments, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", io.StringIO(stdin)):
            code = main(arguments)
        return code, json.loads(out.getvalue() or err.getvalue())

    def test_restore_reviewed_rename_keeps_current_identity_and_skips_unrelated_edits(self):
        old = suite()
        now = suite()
        now["cases"][0].update(case_id="renamed", expected_passed=False)
        now["cases"][1]["response"] = {"edited": True}
        path = self.save("current", now)
        args = ("merge-suites", path, self.suite, "--restore-labels")
        move = ("--rename", "pass", "renamed")
        self.assertFalse(self.call(*args)[1]["cases"][0]["expected_passed"])
        code, restored = self.call(*args, *move)
        self.assertEqual(code, 0)
        now["cases"][0]["expected_passed"] = True
        self.assertEqual(restored, now)
        for extra in [move + move, ("--rename", "missing", "renamed")]:
            self.assertEqual(self.call(*args, *extra)[0], 2)
        self.assertEqual(self.call(*args[:-1], *move)[0], 2)
        old["cases"].append(dict(old["cases"][0], case_id="duplicate"))
        self.assertEqual(self.call("merge-suites", path, self.save("ambiguous", old),
                                   "--restore-labels", *move)[0], 2)

    def test_require_consistent_before_publishing_assembled_shards(self):
        case = suite()["cases"][0]
        peer = dict(case, case_id="peer")
        def save(name, *cases):
            return self.save(name, {"suite_version": "1.0", "cases": list(cases)})
        source = save("source", peer, case)
        left = save("left", case)
        right = save("right", dict(peer, expected_passed=False))
        dest = self.root / "existing"
        dest.write_text("preserve", encoding="utf-8")
        for options in [(), ("--restore-order", source), ("--skip-identical",)]:
            args = ("merge-suites", left, right, *options)
            self.assertEqual(self.call(*args)[0], 0)
            self.assertEqual(self.call(*args, "--require-consistent", "--output", str(dest))[0], 2)
            self.assertEqual(dest.read_text(encoding="utf-8"), "preserve")
        code, restored = self.call("merge-suites", left, save("fixed", peer), "--restore-order", source,
                                   "--require-consistent")
        self.assertEqual(code, 0)
        self.assertEqual(restored["cases"], [peer, case])

    def test_review_renames_only_when_unique_and_labels_changed(self):
        def case(key, n, verdict=True):
            return {"case_id": key, "response": {"n": n}, "expected_passed": verdict}

        before = self.save("before", {"suite_version": "1.1", "cases": [
            case("old", 1), case("x", 2), case("y", 2), case("stable", 3), case("same", 4)]})
        after = self.save("after", {"suite_version": "1.1", "cases": [
            case("new", 1, False), case("ambiguous", 2, False), case("stable", 3, False), case("other", 4)]})
        args = ("select-changes", before, after)
        self.assertEqual(self.call(*args, "--include-renames")[0], 2)
        code, result = self.call(*args, "--expectations-only", "--include-renames")
        self.assertEqual(code, 0)
        self.assertEqual(result["cases"], [case("new", 1, False), case("stable", 3, False)])
        self.assertEqual(self.call(*args, "--expectations-only")[1]["cases"], [case("stable", 3, False)])

    def test_extend_review_assignments_without_moving_prior_cases(self):
        original = suite()
        more = suite()
        more["cases"].reverse()
        more["cases"].extend([dict(original["cases"][1], case_id="duplicate"),
                              dict(original["cases"][0], case_id="new", response={"action": 1})])
        expanded = self.save("expanded", more)
        for mode in ("--group-responses", "--stratify-groups"):
            parts = []
            for index in range(2):
                partition = self.save("part", {"index": index, "count": 2})
                _, old = self.call("shard-suite", self.suite, partition, mode)
                args = ("shard-suite", expanded, partition, mode, "--extend-from", self.suite)
                code, result = self.call(*args)
                self.assertEqual(code, 0)
                ids = [case["case_id"] for case in result["cases"]]
                self.assertEqual("duplicate" in ids, "missing" in ids)
                self.assertTrue(all(case in result["cases"] for case in old["cases"]))
                parts.extend(ids)
            self.assertCountEqual(parts, [case["case_id"] for case in more["cases"]])
        prior = Path(self.suite).read_bytes()
        for extra in [("--extend-from", self.suite), ("--output", self.suite)]:
            self.assertEqual(self.call(*args, *extra)[0], 2)
        self.assertEqual(Path(self.suite).read_bytes(), prior)
        self.assertEqual(self.call("shard-suite", expanded, partition, "--extend-from", self.suite)[0], 2)
        self.assertEqual(self.call("shard-suite", "-", "-", mode, "--extend-from", self.suite)[0], 2)
        more["cases"][0]["response"] = {"action": 0}
        self.save("expanded", more)
        self.assertEqual(self.call(*args)[0], 2)

    def test_replay_only_novel_response_content_preserves_order_and_types(self):
        incoming = suite()
        incoming["cases"][0]["case_id"] = "renamed"
        incoming["cases"][1]["expected_passed"] = True
        incoming["cases"][2]["response"] = {"action": 0}
        incoming["cases"].append(dict(incoming["cases"][-1], case_id="other"))
        args = ("select-changes", self.suite, self.save("other", incoming), "--novel-responses")
        self.assertEqual(self.call(*args)[1]["cases"], incoming["cases"][2:])
        for flag in ("--removed", "--expectations-only", "--include-renames"):
            self.assertEqual(self.call(*args, flag)[0], 2)
        self.assertEqual(self.call("select-changes", self.suite, self.suite, "--novel-responses")[0], 2)

    def test_stratify_keeps_duplicate_groups_whole_and_spreads_verdicts(self):
        cases = [{"case_id": key, "response": {"n": n}, "expected_passed": bool(n % 2)}
                 for key, n in zip("abcdef", (1, 2, 1, 2, 3, 4))]
        path = self.save("source", {"suite_version": "1.1", "cases": cases})
        args = ("shard-suite", path, "-", "--stratify-groups")
        for index, ids in enumerate(("acf", "bde")):
            part = json.dumps({"count": 2, "index": index})
            code, result = self.call(*args, stdin=part)
            self.assertEqual(code, 0)
            self.assertEqual(result["cases"], [c for c in cases if c["case_id"] in ids])
        self.assertEqual(self.call(*args, "--balance-verdicts", stdin=part)[0], 2)
        self.assertEqual(self.call(*args, stdin='{"count": 5, "index": 0}')[0], 2)

    def test_diff_surfaces_only_unique_response_matches_across_changed_ids(self):
        def case(key, value):
            return {"case_id": key, "response": {"omitted": value}, "expected_passed": True}

        before = self.save("before", {"suite_version": "1.1", "cases": [
            case("a", True), case("b", 1), case("c", False), case("shared", False), case("d", 2)]})
        after = self.save("after", {"suite_version": "1.1", "cases": [
            case("z", 1), dict(case("x", True), expected_rules={}), case("y", False),
            case("shared", False), case("e", 2), case("f", 2)]})
        code, result = self.call("diff-suites", before, after, "--strict-exit")
        self.assertEqual(code, 1)
        self.assertEqual(result["possible_renames"], [
            {"removed_id": "a", "added_id": "x", "changed_fields": ["expected_rules"]},
            {"removed_id": "b", "added_id": "z", "changed_fields": []}])
        self.assertEqual(result["removed"], ["a", "b", "c", "d"])
        self.assertNotIn("omitted", json.dumps(result))

    def test_audit_separates_disagreement_and_gaps_by_distinct_input(self):
        good = {"passed": True, "reason_code": "RULE_SATISFIED"}
        bad = {"passed": False, "reason_code": "FIELD_MISSING"}

        def case(key, value, label):
            return {"case_id": key, "response": {"omitted": value}, "expected_passed": label["passed"],
                    "expected_rules": {"r": label}}

        path = self.save("cases", {"suite_version": "1.1", "cases": [
            case("a", True, good), case("b", True, good), case("c", 1, bad), case("d", 1, good),
            case("e", 2, bad), dict(case("f", 3, good), expected_rules={}),
            case("g", 4, dict(bad, reason_code="VALUE_NOT_EQUAL"))]})
        code, result = self.call("audit-assertions", self.policy, path, "--strict-exit")
        self.assertEqual(code, 1)
        self.assertEqual(result["distinct_response_count"], 5)
        self.assertEqual(result["assertion_coverage"]["r"], {
            "passed": 1, "failed": 1, "conflicting": 1, "skipped": 0, "incompatible": 1, "unasserted": 1})
        self.assertNotIn("omitted", json.dumps(result))

    def test_no_positive_credit_for_a_guard_skip(self):
        guarded = policy()
        guarded["schema_version"] = "1.2"
        guarded["rules"][0]["when"] = [{"path": "mode", "values": ["on"]}]
        case = {"case_id": "skip", "response": {}, "expected_passed": True,
                "expected_rules": {"r": {"passed": True, "reason_code": "RULE_NOT_APPLICABLE"}}}
        path = self.save("skips", {"suite_version": "1.1", "cases": [case]})
        code, result = self.call("audit-assertions", self.save("guard", guarded), path, "--strict-exit")
        self.assertEqual(code, 0)
        self.assertEqual(result["assertion_coverage"]["r"]["skipped"], 1)
        self.assertEqual(result["assertion_coverage"]["r"]["passed"], 0)

    def test_recover_only_labels_on_unchanged_responses(self):
        a = {"case_id": "a", "response": {"flag": True}, "expected_passed": True}
        b = dict(a, case_id="b", response={"flag": 2})
        new = dict(b, case_id="extra")
        source = self.save("source", {"suite_version": "1.1", "cases": [
            a, dict(b, response={"flag": 1}), dict(a, case_id="removed")]})
        current = self.save("current", {"suite_version": "1.1", "cases": [
            b, dict(a, expected_passed=False, expected_rules={}), new]})
        code, data = self.call("merge-suites", current, source, "--restore-labels")
        self.assertEqual(code, 0)
        self.assertEqual(data["cases"], [b, a, new])
        out = self.root / "export"
        out.write_bytes(b"prior")
        for subset in [[dict(a, response={"flag": 1})], [dict(b, expected_passed=False)]]:
            prior = self.save("prior", {"suite_version": "1.1", "cases": subset})
            self.assertEqual(self.call("merge-suites", current, prior, "--restore-labels", "--output", str(out))[0], 2)
            self.assertEqual(out.read_bytes(), b"prior")

    def test_preserve_a_cited_representative_and_all_combined_assertions(self):
        rule = {"passed": True, "reason_code": "RULE_SATISFIED"}
        a = {"case_id": "a", "response": {}, "expected_passed": True, "expected_rules": {"first": rule}}
        b = dict(a, case_id="b", response={"n": 1})
        c = dict(a, case_id="c", expected_rules={"last": rule})
        path = self.save("duplicates", {"suite_version": "1.1", "cases": [a, b, c]})
        args = ["deduplicate-suite", path, "--combine-assertions", "--keep", "c"]
        code, result = self.call(*args)
        self.assertEqual(code, 0)
        self.assertEqual(result["cases"], [b, dict(c, expected_rules={"first": rule, "last": rule})])
        for key in ["a", "c", "unknown"]:
            self.assertEqual(self.call(*args, "--keep", key)[0], 2)

    def test_inspect_suite_detects_an_impossible_pass_even_without_duplicate_inputs(self):
        case = {"case_id": "solo", "response": {"private": "omitted-value"}, "expected_passed": True,
                "expected_rules": {"flag": {"passed": False, "reason_code": "FIELD_MISSING"}}}
        fixtures = {"suite_version": "1.1", "cases": [case]}
        def inspect():
            return self.call("inspect-suite", "-", "--strict-exit", stdin=json.dumps(fixtures))
        code, result = inspect()
        self.assertEqual((code, result["contradictory_case_ids"]), (1, ["solo"]))
        self.assertEqual(result["duplicate_responses"], [])
        self.assertNotIn("omitted-value", json.dumps(result))
        fixtures["cases"].append({**case, "case_id": "peer", "expected_rules": {}})
        self.assertTrue(inspect()[1]["duplicate_responses"][0]["conflicting_expectations"])
        # An unasserted failure remains possible when the case expects failure.
        for item in fixtures["cases"]:
            item["expected_passed"] = False
        code, result = inspect()
        self.assertEqual((code, result["contradictory_case_ids"], result["consistent_expectations"]), (0, [], True))

    def test_explain_and_export_conflicts_without_blame_for_unasserted_rules(self):
        bad = {"passed": False, "reason_code": "FIELD_MISSING"}
        other = {"passed": False, "reason_code": "VALUE_NOT_FALSE"}
        first = {"case_id": "a", "response": {"tag": "hidden"}, "expected_passed": False}
        cases = [{**first, "expected_rules": {"r": bad}},
                 {**first, "case_id": "b", "response": {"tag": 0}},
                 {**first, "case_id": "peer", "expected_rules": {"s": bad}},
                 {**first, "case_id": "c", "expected_rules": {"r": other}},
                 {**first, "case_id": "solo", "response": {"tag": False}, "expected_passed": True,
                  "expected_rules": {"r": bad}}]
        path = self.save("review.json", {"suite_version": "1.1", "cases": cases})
        code, report = self.call("inspect-suite", path, "--explain-conflicts", "--strict-exit")
        self.assertEqual(code, 1)
        self.assertNotIn("hidden", json.dumps(report))
        self.assertEqual(report.pop("conflicts"), [
            {"kind": "rule", "rule_id": "r", "case_ids": ["a", "c"]},
            {"kind": "impossible_pass", "rule_id": "r", "case_ids": ["solo"]}])
        self.assertEqual(report, self.call("inspect-suite", path)[1])
        target = self.root / "review-only.json"
        self.assertEqual(self.call("select-conflicts", path, "--output", str(target))[0], 0)
        previous = target.read_bytes()
        self.assertEqual(json.loads(previous)["cases"], [cases[i] for i in (0, 2, 3, 4)])
        self.assertEqual(self.call("select-conflicts", self.suite, "--output", str(target))[0], 2)
        self.assertEqual(target.read_bytes(), previous)
        legacy = {"suite_version": "1.0", "cases": [first, {**first, "case_id": "d", "expected_passed": True}]}
        self.assertEqual(self.call("select-conflicts", "-", stdin=json.dumps(legacy)), (0, legacy))
        self.assertEqual(self.call("inspect-suite", "-", "--explain-conflicts", stdin=json.dumps(legacy))[1]
                         ["conflicts"], [{"kind": "verdict", "case_ids": ["a", "d"]}])

    def test_retry_import_skips_only_whole_matching_cases(self):
        first, second, third = suite()["cases"]
        new = {**third, "case_id": "new"}
        target = self.root / "result.json"

        def merge(left, cases, *flags):
            payload = {"suite_version": "1.0", "cases": cases}
            return self.call("merge-suites", left, "-", *flags, "--output", str(target), stdin=json.dumps(payload))[0]

        overlap = [second, new, first]
        self.assertEqual(merge(self.suite, overlap), 2)
        self.assertEqual(merge(self.suite, overlap, "--skip-identical"), 0)
        before = target.read_bytes()
        self.assertEqual(json.loads(before)["cases"], [first, second, third, new])
        copy = self.save("again.json", json.loads(before))
        self.assertEqual(merge(copy, overlap, "--skip-identical"), 0)
        for changed in ({**first, "response": {"action": 0}}, {**second, "expected_passed": True}):
            self.assertEqual(merge(self.suite, [new, changed], "--skip-identical"), 2)
        self.assertEqual(merge(self.suite, overlap, "--skip-identical", "--apply-expectations"), 2)
        self.assertEqual(target.read_bytes(), before)

    def test_apply_review_preserves_other_assertions_and_rejects_stale_or_inconsistent_edits(self):
        good = {"passed": True, "reason_code": "RULE_SATISFIED"}
        bad = {"passed": False, "reason_code": "FIELD_MISSING"}
        first, second, third = suite()["cases"]
        first["expected_rules"] = {"r": good, "extra": good}
        peer = {**first, "case_id": "peer", "expected_rules": {}}
        source = {"suite_version": "1.1", "cases": [first, second, third, peer]}
        left = self.save("review-base.json", source)
        target = self.root / "corrected.json"

        def apply(cases):
            return self.call("merge-suites", left, "-", "--apply-expectations", "--output", str(target),
                             stdin=json.dumps({"suite_version": "1.1", "cases": cases}))[0]

        change = {**first, "expected_passed": False, "expected_rules": {"r": bad}}
        self.assertEqual(apply([{**peer, "expected_passed": False}, change]), 0)
        before = target.read_bytes()
        self.assertEqual(json.loads(before)["cases"], [
            {**change, "expected_rules": {"r": bad, "extra": good}}, second, third, {**peer, "expected_passed": False}])
        for item in [change, {**change, "expected_passed": True}, {**first, "response": {"action": 0}},
                     {**first, "case_id": "absent"}]:
            self.assertEqual(apply([{**second, "expected_passed": True}, item]), 2)
            self.assertEqual(target.read_bytes(), before)
        self.assertEqual(json.loads(Path(left).read_bytes()), source)

    def test_holdout_keeps_all_peers_and_distinguishes_numbers_from_booleans(self):
        first = dict(case_id="a", response={"x": 1, "y": False}, expected_passed=True)
        other = dict(first, case_id="b", response={"x": True, "y": False})
        peer = dict(first, case_id="c", response={"y": False, "x": 1}, expected_passed=False)
        source = self.save("source", dict(suite_version="1.0", cases=[first, other, peer]))
        def split(keys, *flags):
            return self.call("select-suite", source, "-", *flags, stdin=json.dumps(keys))
        self.assertEqual(split(["c"], "--with-peers")[1]["cases"], [first, peer])
        self.assertEqual(split(["c"], "--with-peers", "--exclude")[1]["cases"], [other])
        self.assertEqual(split(["c"], "--exclude")[1]["cases"], [first, other])
        self.assertEqual(split(["c", "b"], "--with-peers", "--exclude")[0], 2)
        self.assertEqual(split(["typo"], "--exclude")[0], 2)

    def test_replacement_retires_obsolete_assertions_on_reviewed_cases_only(self):
        label = dict(passed=True, reason_code="RULE_SATISFIED")
        first, other = suite()["cases"][:2]
        first["expected_rules"] = {"r": label, "retired": label}
        source = self.save("source", dict(suite_version="1.1", cases=[first, other]))
        target = self.root / "edited"
        def replace(row, *options):
            return self.call("merge-suites", source, "-", "--replace-expectations", "--output", str(target),
                             *options, stdin=json.dumps(dict(suite_version="1.1", cases=[row])))[0]
        for rules in ({"r": label}, {}):
            reviewed = dict(first, expected_rules=rules)
            self.assertEqual(replace(reviewed), 0)
            self.assertEqual(json.loads(target.read_bytes())["cases"], [reviewed, other])
        saved = target.read_bytes()
        for invalid in [suite()["cases"][0], dict(first, response={}), dict(first, case_id="absent"),
                        dict(first, expected_rules={"r": dict(passed=False, reason_code="FIELD_MISSING")})]:
            self.assertEqual(replace(invalid), 2)
            self.assertEqual(target.read_bytes(), saved)
        self.assertEqual(replace(first, "--apply-expectations"), 2)

    def test_combine_assertions_preserves_order_types_and_previous_export_on_conflict(self):
        passed = {"passed": True, "reason_code": "RULE_SATISFIED"}
        missing = {"passed": False, "reason_code": "FIELD_MISSING"}
        first = {"case_id": "one", "response": {"a": False}, "expected_passed": False}
        numeric = {**first, "case_id": "two", "response": {"a": 0}}
        left = {**first, "case_id": "left", "expected_rules": {"a": passed}}
        right = {**first, "case_id": "right", "expected_rules": {"b": missing}}
        rows = [first, numeric, left, right, {**left, "case_id": "same"}]
        target = self.root / "combined.json"
        def combine(cases):
            source = json.dumps({"suite_version": "1.1", "cases": cases})
            return self.call("deduplicate-suite", "-", "--combine-assertions", "--output", str(target), stdin=source)
        self.assertEqual(combine(rows)[0], 0)
        result = target.read_bytes()
        self.assertEqual(json.loads(result)["cases"], [
            {**first, "expected_rules": {"a": passed, "b": missing}}, numeric])
        for conflict in ({"expected_passed": True}, {"expected_rules": {"a": missing}},
                         {"response": {}, "expected_passed": True, "expected_rules": {"a": missing}}):
            self.assertEqual(combine(rows + [{**first, **conflict, "case_id": "bad"}])[0], 2)
            self.assertEqual(target.read_bytes(), result)

    def test_review_only_labels_on_existing_unchanged_responses(self):
        a, b, c, d = [dict(case_id=k, response={"x": k}, expected_passed=False) for k in "abcd"]
        before = self.save("before", dict(suite_version="1.1", cases=[a, b, c]))
        rule = {"x": {"passed": False, "reason_code": "FIELD_MISSING"}}
        cases = [dict(c, expected_rules=rule), dict(b, response={}, expected_passed=True),
                 dict(a, expected_passed=True), d]
        after = self.save("after", dict(suite_version="1.1", cases=cases))
        code, result = self.call("select-changes", before, after, "--expectations-only")
        self.assertEqual((code, result["cases"]), (0, [cases[0], cases[2]]))
        for file, flags in [(before, []), (after, ["--removed"])]:
            self.assertEqual(self.call("select-changes", before, file, "--expectations-only", *flags)[0], 2)

    def test_shard_balances_expected_verdicts_and_size_without_reordering(self):
        for verdicts in ("101010", "10000", "11111", "0001110"):
            cases = [dict(case_id="c" + str(i), response={}, expected_passed=v == "1")
                     for i, v in enumerate(verdicts)]
            source = self.save("mixed", dict(suite_version="1.1", cases=cases))
            for count in range(1, len(cases) + 1):
                shards = []
                for index in range(count):
                    part = self.save("part", dict(index=index, count=count))
                    code, result = self.call("shard-suite", source, part, "--balance-verdicts")
                    self.assertEqual(code, 0)
                    shards.append(result["cases"])
                    self.assertEqual(shards[-1], [c for c in cases if c in shards[-1]])
                self.assertCountEqual([c for shard in shards for c in shard], cases)
                for value in (True, False, None):
                    sizes = [sum(value is None or c["expected_passed"] == value for c in shard)
                             for shard in shards]
                    self.assertLessEqual(max(sizes) - min(sizes), 1)
        self.assertEqual(self.call("shard-suite", source, part, "--balance-verdicts", "--group-responses")[0], 2)

    def test_select_changes_exports_replayable_edits_in_incoming_order(self):
        passed, missing, wrong = suite()["cases"]
        extra = {**wrong, "case_id": "new"}
        assertion = {**passed, "expected_rules": {"r": {"passed": True, "reason_code": "RULE_SATISFIED"}}}
        # JSON true and 1 compare equal in Python but represent different fixtures.
        numeric = {**wrong, "response": {"action": 1}}
        target = self.root / "updates.json"

        def select(cases):
            incoming = {"suite_version": "1.1", "cases": cases}
            return self.call("select-changes", self.suite, "-", "--output", str(target), stdin=json.dumps(incoming))

        self.assertEqual(select([numeric, missing, extra, assertion])[0], 0)
        saved = target.read_bytes()
        self.assertEqual(json.loads(saved), {"suite_version": "1.1", "cases": [numeric, extra, assertion]})
        self.assertIs(type(json.loads(saved)["cases"][0]["response"]["action"]), int)
        self.assertEqual(self.call("run-suite", self.policy, str(target), "--strict-exit")[0], 0)
        for cases in ([passed, missing, wrong], [wrong, passed, missing], [missing], [extra, extra]):
            self.assertEqual(select(cases)[0], 2)
            self.assertEqual(target.read_bytes(), saved)

    def test_import_capture_preflight_shard_and_replay(self):
        responses = self.save("responses.json", [{"action": False}, {}, {"action": True}])
        imported = str(self.root / "imported.json")
        self.assertEqual(self.call("import-responses", responses, "-", "--output", imported,
                                   stdin="[true, false, false]"), (0, {"output_written": True}))
        self.assertEqual(self.call("validate-suite", imported)[0], 0)
        captured = str(self.root / "captured.json")
        self.assertEqual(self.call("capture-assertions", self.policy, imported, "--output", captured)[0], 0)
        self.assertEqual(self.call("audit-assertions", self.policy, captured, "--strict-exit")[0], 0)
        self.assertEqual(self.call("check-suite", self.policy, captured, "--strict-exit")[0], 0)
        self.assertEqual(self.call("diff-suites", imported, captured, "--strict-exit")[0], 1)
        self.assertEqual(self.call("diff-suites", captured, captured, "--strict-exit")[0], 0)
        shard = str(self.root / "shard.json")
        self.assertEqual(self.call("shard-suite", captured, "-", "--output", shard,
                                   stdin='{"index":0,"count":2}')[0], 0)
        replay = str(self.root / "replay.json")
        self.assertEqual(self.call("create-replay", self.policy, shard, "--output", replay)[0], 0)
        self.assertEqual(self.call("replay", replay, "--strict-exit")[0], 0)
        self.assertEqual(self.call("deduplicate-suite", captured)[0], 0)
        code, failed = self.call("select-outcomes", self.policy, captured, "-", stdin='"failed"')
        self.assertEqual(code, 0)
        self.assertEqual(len(failed["cases"]), 2)
        migrated = policy()
        migrated["rules"][0].update(kind="equals", value=False)
        candidate = self.save("candidate.json", migrated)
        code, migration = self.call("migration-expectations", self.policy, candidate, captured, "--strict-exit")
        self.assertEqual(code, 1)
        self.assertEqual(migration["regressions"], ["case-003"])

    def test_keep_named_cases_during_reduction(self):
        raw = suite()
        raw["cases"].append(dict(raw["cases"][0], case_id="anchor"))
        source = self.save("source.json", raw)
        args = ("reduce-suite", self.policy, source, "--preserve-witnesses", "--min-distinct", "1")
        self.assertEqual(self.call(*args)[1], suite())
        code, kept = self.call(*args, "--keep-case", "anchor")
        self.assertEqual(code, 0)
        self.assertEqual(kept["cases"], raw["cases"][1:])
        self.assertEqual(self.call(*args, "--keep-case", "anchor", "--keep-case", "pass")[1], raw)
        for extra in (["--keep-case", "absent"], ["--keep-case", "pass"] * 2):
            self.assertEqual(self.call(*args, *extra)[0], 2)

    def test_select_regressions_exports_only_new_mismatches_for_replay(self):
        def save_policy(name, value):
            rules = [{"rule_id": key, "kind": "equals", "path": key, "value": value} for key in ("x", "y")]
            return self.save(name, {**policy(), "rules": rules})

        left, right = save_policy("left.json", 1), save_policy("right.json", 2)
        swap = {"case_id": "swap", "response": {"x": 1, "y": 2}, "expected_passed": False,
                "expected_rules": {key: {"passed": True, "reason_code": "RULE_SATISFIED"} for key in ("x", "y")}}
        stable = {"case_id": "old", "response": {}, "expected_passed": True}
        recovered = {"case_id": "fixed", "response": {"x": 2, "y": 2}, "expected_passed": True}
        regression = {"case_id": "lost", "response": {"x": 1, "y": 1}, "expected_passed": True}
        source = self.save("cases.json", {"suite_version": "1.1", "cases": [swap, stable, recovered, regression]})
        target = self.root / "regressions.json"
        args = ("select-regressions", left, right, source, "--output", str(target))
        self.assertEqual(self.call(*args)[0], 0)
        self.assertEqual(json.loads(target.read_bytes())["cases"], [regression])
        self.assertEqual(self.call(*args, "--by-assertion")[0], 0)
        saved = target.read_bytes()
        self.assertEqual(json.loads(saved), {"suite_version": "1.1", "cases": [swap, regression]})
        self.assertEqual(self.call("run-suite", right, str(target), "--strict-exit")[0], 1)
        self.assertEqual(self.call("migration-expectations", left, right, str(target),
                                   "--by-assertion", "--strict-exit")[0], 1)
        self.assertEqual(self.call(*args, "--rule", "x")[0], 0)
        saved = target.read_bytes()
        self.assertEqual(json.loads(saved)["cases"], [swap])
        for extra in (["--rule", "y"], ["--rule", "absent"], ["--rule", "x"] * 2,
                      ["--rule", "x", "--rule", "absent"]):
            self.assertEqual(self.call(*args, *extra)[0], 2)
            self.assertEqual(target.read_bytes(), saved)
        for extra in ([], ["--by-assertion"]):
            self.assertEqual(self.call("select-regressions", left, left, source, *extra,
                                       "--output", str(target))[0], 2)
            self.assertEqual(target.read_bytes(), saved)

    def test_assertion_swap_inside_an_existing_failure(self):
        def two_rules(value):
            return {**policy(), "rules": [{"rule_id": key, "kind": "equals", "path": key, "value": value}
                                          for key in ("x", "y")]}
        left = self.save("left.json", two_rules(1))
        right = self.save("right.json", two_rules(2))
        case = {"case_id": "swap", "response": {"x": 1, "y": 2, "other": "private-marker"},
                "expected_passed": False,
                "expected_rules": {key: {"passed": True, "reason_code": "RULE_SATISFIED"} for key in ("x", "y")}}
        source = self.save("cases.json", {"suite_version": "1.1", "cases": [case]})
        args = ("migration-expectations", left, right, source)
        code, default = self.call(*args, "--strict-exit")
        self.assertEqual(code, 0)
        self.assertNotIn("assertion_changes", default)
        code, result = self.call(*args, "--strict-exit", "--by-assertion")
        self.assertEqual(code, 1)
        self.assertEqual(result["still_mismatched"], ["swap"])
        self.assertEqual(result["assertion_changes"], [{"case_id": "swap", "new_mismatches": ["x"],
                         "resolved_mismatches": ["y"], "verdict_change": None}])
        self.assertNotIn("private-marker", json.dumps(result))
        self.assertEqual(self.call(*args, "--by-assertion")[0], 0)
        self.assertEqual(self.call("migration-expectations", left, left, source,
                                   "--by-assertion", "--strict-exit")[0], 0)

    def test_assertion_mode_includes_verdict_only_regressions_and_recoveries(self):
        current = policy()
        current["rules"][0].update(kind="equals", value=True)
        candidate = self.save("changed.json", current)
        code, result = self.call("migration-expectations", self.policy, candidate, self.suite,
                                 "--by-assertion", "--strict-exit")
        self.assertEqual(code, 1)
        self.assertEqual([(row["case_id"], row["verdict_change"]) for row in result["assertion_changes"]],
                         [("pass", "regression"), ("wrong", "regression")])
        code, result = self.call("migration-expectations", candidate, self.policy, self.suite,
                                 "--by-assertion", "--strict-exit")
        self.assertEqual(code, 0)
        self.assertTrue(result["no_new_mismatches"])
        self.assertEqual(result["assertion_changes"][0]["verdict_change"], "recovery")

    def test_keyed_import_can_remove_the_join_field_without_touching_nested_data(self):
        rows = [{"ticket": "b", "nested": {"ticket": "keep"}}, {"ticket": "a"}]
        path = self.save("responses", rows)
        args = ("import-responses", path, "-", "--drop-id-field")
        labels = json.dumps({"a": False, "b": True})
        self.assertEqual(self.call(*args, stdin="[true, false]")[0], 2)
        code, out = self.call(*args, "--id-field", "ticket", stdin=labels)
        self.assertEqual(code, 0)
        self.assertEqual(out["cases"], [
            dict(case_id="b", response={"nested": {"ticket": "keep"}}, expected_passed=True),
            dict(case_id="a", response={}, expected_passed=False)])
        self.assertEqual(json.loads(Path(path).read_bytes()), rows)
        self.assertEqual(self.call(*args, "--id-field", "ticket", stdin='{"a": true}')[0], 2)

    def test_any_and_all_rule_selection_require_actual_assertions_for_matching(self):
        current = policy()
        current["rules"].append(dict(rule_id="s", kind="false", path="extra"))
        policy_file = self.save("both", current)
        cases = suite()
        cases["suite_version"] = "1.1"
        cases["cases"][2]["response"]["extra"] = False
        missing = {"passed": False, "reason_code": "FIELD_MISSING"}
        cases["cases"][0]["expected_rules"] = {"s": missing}
        cases["cases"][1]["expected_rules"] = {"r": missing, "s": missing}
        cases["cases"][2]["expected_rules"] = {"s": missing}
        args = ("select-outcomes", policy_file, self.save("labels", cases), "-")
        for mode, union, intersection in [("failed", [0, 1, 2], [1]), ("matched", [0, 1], [1]),
                                           ("mismatched", [2], []), ("passed", [0, 2], [])]:
            for flag, indexes in (("--any-rule", union), ("--all-rule", intersection)):
                code, result = self.call(*args, flag, "r", flag, "s", stdin=json.dumps(mode))
                self.assertEqual(code, 0 if indexes else 2)
                if indexes:
                    self.assertEqual(result["cases"], [cases["cases"][i] for i in indexes])
        for extra in [("--any-rule", "r"), ("--any-rule", "unknown"), ("--all-rule", "s"), ("--rule", "s")]:
            self.assertEqual(self.call(*args, "--any-rule", "r", *extra, stdin='"failed"')[0], 2)

    def test_keyed_import_preserves_response_order_and_refuses_ambiguous_labels(self):
        responses = [{"ticket": "b", "n": 2}, {"ticket": "a", "n": 1}]
        output = self.root / "prior.json"
        def run(rows, labels, *args):
            return self.call("import-responses", self.save("rows", rows), "-", "--id-field", "ticket",
                             "--output", str(output), *args, stdin=json.dumps(labels))[0]
        verdicts = {"a": True, "b": False}
        for rows in (responses, responses[::-1]):
            self.assertEqual(run(rows, verdicts), 0)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["cases"], [dict(case_id=r["ticket"], response=r,
                                                    expected_passed=verdicts[r["ticket"]]) for r in rows])
        prior = output.read_bytes()
        for rows, labels in [(responses, {"a": True, "c": False}), (responses, dict(verdicts, c=True)),
                             (responses, {"a": 1, "b": False}), ([{}, {}], verdicts),
                             (responses[:1] * 2, {"b": False}), (responses, [True, False])]:
            self.assertEqual(run(rows, labels), 2)
            self.assertEqual(output.read_bytes(), prior)
        self.assertEqual(run(responses, verdicts, "--id-field", "ticket"), 2)

    def test_export_missing_assertions_without_replacing_original_values(self):
        current = policy()
        current["rules"].append(dict(rule_id="s", kind="false", path="extra"))
        policy_file = self.save("both", current)
        complete = {"passed": True, "reason_code": "RULE_SATISFIED"}
        cases = [dict(case_id=key, response={}, expected_passed=True,
                      expected_rules={k: complete for k in rules})
                 for key, rules in (("one", "r"), ("two", "rs"), ("three", "s"), ("four", ""))]
        source = self.save("partial", dict(suite_version="1.1", cases=cases))
        cmd = ("select-unasserted", policy_file, source)
        self.assertEqual(self.call(*cmd)[1]["cases"], [cases[0], cases[2], cases[3]])
        self.assertEqual(self.call(*cmd, "--rule", "r")[1]["cases"], cases[2:])
        self.assertEqual(self.call(*cmd, "--rule", "r", "--rule", "s"), self.call(*cmd))
        self.assertEqual(self.call(*cmd, "--rule", "r", "--rule", "r")[0], 2)
        self.assertEqual(self.call(*cmd, "--rule", "unknown")[0], 2)
        self.assertEqual(self.call("select-unasserted", self.policy, self.suite), (0, suite()))
        self.save("partial", dict(suite_version="1.1", cases=[cases[1]]))
        self.assertEqual(self.call(*cmd)[0], 2)

    def test_all_new_inputs_are_protected_before_loading(self):
        calls = [
            ("validate-suite", self.suite),
            ("select-conflicts", self.suite),
            ("select-unasserted", self.policy, self.suite),
            ("capture-assertions", self.policy, self.suite),
            ("diff-suites", self.suite, self.suite),
            ("select-changes", self.suite, self.suite),
            ("select-regressions", self.policy, "candidate.json", self.suite),
            ("shard-suite", self.suite, "partition.json"),
            ("select-outcomes", self.policy, self.suite, "selection.json"),
            ("deduplicate-suite", self.suite),
            ("audit-assertions", self.policy, self.suite),
            ("migration-expectations", self.policy, "candidate.json", self.suite),
            ("check-suite", self.policy, self.suite),
            ("import-responses", "responses.json", "expectations.json"),
        ]
        for arguments in calls:
            for source in arguments[1:]:
                with self.subTest(command=arguments[0], source=source):
                    with patch("constitutional_agent_testbench.cli._load_json_argument", side_effect=AssertionError("read")):
                        code, result = self.call(*arguments, "--output", source)
                    self.assertEqual(code, 2)
                    self.assertEqual(result["error"]["code"], "INVALID_COMMAND")

    def test_empty_selection_and_invalid_import_preserve_previous_export(self):
        output = self.root / "saved.json"
        output.write_bytes(b"previous")
        code, _ = self.call("select-outcomes", self.policy, self.suite, "-", "--output", str(output),
                            stdin='"mismatched"')
        self.assertEqual(code, 2)
        self.assertEqual(output.read_bytes(), b"previous")
        responses = self.save("responses.json", [{}])
        for text in ("[1]", "[false,false]", "[NaN]", "[]"):
            self.assertEqual(self.call("import-responses", responses, "-", "--output", str(output), stdin=text)[0], 2)
            self.assertEqual(output.read_bytes(), b"previous")
        self.assertEqual(self.call("import-responses", "-", "-")[0], 2)

    def test_incompatible_assertions_return_a_completed_failing_preflight(self):
        raw = suite()
        raw["suite_version"] = "1.1"
        raw["cases"][0]["expected_rules"] = {"stale": {"passed": True, "reason_code": "RULE_SATISFIED"}}
        path = self.save("stale.json", raw)
        for command in ("audit-assertions", "check-suite"):
            code, result = self.call(command, self.policy, path, "--strict-exit")
            self.assertEqual(code, 1)
            self.assertNotIn("error", result)
