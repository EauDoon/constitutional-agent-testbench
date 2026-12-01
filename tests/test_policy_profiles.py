"""Placement and export with the public synthetic approval policies and retained challenge cases."""

from copy import deepcopy
from itertools import combinations, product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from constitutional_agent_testbench import campaign, joint, profiles, qualification
from constitutional_agent_testbench.workflow import WorkflowInputError
from test_joint_qualification import asset, delivery_pair, scope


class ProfileTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = asset("release-approval/policy-before.json")
        cls.after = asset("release-approval/policy-after.json")
        cls.wider = asset("definition-review/revision-policy.json")
        cls.cases = asset("definition-review/challenge-suite.json")["cases"]
        a = delivery_pair("a", cls.before, cls.after, cls.cases)
        b = delivery_pair("b", cls.after, cls.before, cls.cases)
        cls.roster, cls.delivery = scope(a=a, b=b, c=a)
        cls.choices = profiles.catalog({"current": cls.after, "legacy": cls.before})
        cls.selected = profiles.request(
            cls.roster, cls.choices, {"max_profiles": 2, "together": [["a", "c"]]}
        )

    def inputs(self):
        return self.roster, self.delivery, self.choices, self.selected

    def test_all_members_and_exact_inputs_replay_natively(self):
        report = profiles.plan(*self.inputs())
        self.assertEqual(report["profiles"], {"current": ["a", "c"], "legacy": ["b"]})
        self.assertEqual(report["minimum_profiles"], 2)
        self.assertTrue(profiles.verify(*self.inputs(), report)["verified"])
        seen = []
        for name in report["profiles"]:
            parts = {
                component: profiles.export(*self.inputs(), report, name, component)
                for component in profiles.COMPONENTS
            }
            self.assertTrue(
                joint.verify(parts["roster"], parts["delivery"], parts["policy"], parts["qualification"])[
                    "verified"
                ]
            )
            self.assertTrue(parts["qualification"]["qualifies"])
            for consumer, pin in parts["roster"]["pins"].items():
                seen.append(consumer)
                self.assertEqual(pin, self.roster["pins"][consumer])
                self.assertEqual(parts["delivery"]["packs"][consumer], self.delivery["packs"][consumer])
        self.assertCountEqual(seen, self.roster["pins"])
        self.assertFalse(joint.qualify(self.roster, self.delivery, self.after)["qualifies"])

    def test_independent_exhaustive_assignment_comparison(self):
        all_policies = {"current": self.after, "legacy": self.before, "wider": self.wider}
        names = sorted(self.roster["pins"])
        for size in range(1, 4):
            for keys in combinations(all_policies, size):
                catalog = profiles.catalog({k: all_policies[k] for k in reversed(keys)})
                for together in ([], [["a", "c"]], [["a", "b"]]):
                    for cap in (1, 2):
                        request = profiles.request(
                            self.roster, catalog, {"together": together, "max_profiles": cap}
                        )
                        report = profiles.plan(self.roster, self.delivery, catalog, request)
                        working = []
                        for assignment in product(keys, repeat=len(names)):
                            routes = dict(zip(names, assignment))
                            if any(len({routes[n] for n in group}) != 1 for group in together):
                                continue
                            # Independent ordinary set membership on the existing conditional-status fixtures.
                            if all(
                                (row["response"]["status"] in all_policies[routes[n]]["rules"][1]["values"])
                                == (n != "b")
                                for n in names
                                for row in self.cases
                            ):
                                working.append(tuple(sorted(set(assignment))))
                        minimum = min(map(len, working)) if working else None
                        self.assertEqual(report["minimum_profiles"], minimum)
                        self.assertEqual(report["ready"], minimum is not None and minimum <= cap)
                        if report["ready"]:
                            self.assertEqual(
                                tuple(report["profiles"]),
                                min(item for item in working if len(item) == minimum),
                            )
                        else:
                            self.assertFalse(report["profiles"])

    def test_transitive_co_location_cap_and_native_matching(self):
        for specs, decision, minimum in (
            ([["a", "b"], ["b", "c"]], "uncovered_group", None),
            ([["c", "a"]], "profile_limit_exceeded", 2),
        ):
            req = profiles.request(self.roster, self.choices, {"max_profiles": 1, "together": specs})
            report = profiles.plan(self.roster, self.delivery, self.choices, req)
            self.assertEqual((report["decision"], report["minimum_profiles"]), (decision, minimum))
            self.assertFalse(report["profiles"])
            self.assertTrue(
                profiles.verify(self.roster, self.delivery, self.choices, req, report)["verified"]
            )
            with self.assertRaises(WorkflowInputError):
                profiles.export(self.roster, self.delivery, self.choices, req, report, "current", "roster")
        report = profiles.plan(*self.inputs())
        for consumer, possible in report["eligible_by_consumer"].items():
            for name, policy in self.choices["policies"].items():
                native = qualification.check(
                    self.delivery["packs"][consumer], self.roster["pins"][consumer], policy
                )
                self.assertEqual(name in possible, native["qualifies"])

    def test_determinism_and_shared_profile_tie(self):
        catalog = profiles.catalog({"third": self.wider, "z": self.before, "first": self.after})
        req = profiles.request(self.roster, catalog, {"together": [["c", "a"]], "max_profiles": 2})
        plan = profiles.plan(self.roster, self.delivery, catalog, req)
        self.assertEqual(plan["profiles"], {"first": ["a", "c"], "z": ["b"]})
        reordered = {"delivery_version": "1.0", "packs": dict(reversed(list(self.delivery["packs"].items())))}
        self.assertEqual(profiles.plan(self.roster, reordered, catalog, req), plan)
        wrong = deepcopy(plan)
        wrong["profiles"] = {"third": ["a", "c"], "z": ["b"]}
        self.assertFalse(profiles.verify(self.roster, self.delivery, catalog, req, wrong)["verified"])

    def test_independent_request_rejects_changed_inputs_and_malformed_units(self):
        other = profiles.catalog({"current": self.wider, "legacy": self.before})
        with self.assertRaises(WorkflowInputError):
            profiles.plan(self.roster, self.delivery, other, self.selected)
        incomplete = deepcopy(self.delivery)
        del incomplete["packs"]["b"]
        with self.assertRaises(WorkflowInputError):
            profiles.plan(self.roster, incomplete, self.choices, self.selected)
        small_roster = deepcopy(self.roster)
        del small_roster["pins"]["b"]
        with self.assertRaises(WorkflowInputError):
            profiles.plan(small_roster, incomplete, self.choices, self.selected)
        for units in ([["a"], ["c"]], [["a", "b"], ["b", "c"]], [["c", "b", "a"]], [["a", "b", "x"]]):
            with self.assertRaises(WorkflowInputError):
                profiles.plan(self.roster, self.delivery, self.choices, dict(self.selected, units=units))
        for change in (
            {"max_profiles": True},
            {"max_profiles": 17},
            {"together": [["a", "x"]]},
            {"together": [["b", "b"]]},
        ):
            with self.assertRaises(WorkflowInputError):
                profiles.request(self.roster, self.choices, {"together": [], "max_profiles": 2, **change})
        with self.assertRaises(WorkflowInputError):
            profiles.catalog({"one": self.after, "other": self.after})
        with patch.object(campaign, "MAX_RULE_CASES", 1), self.assertRaises(WorkflowInputError):
            profiles.plan(*self.inputs())

    def test_export_refuses_omission_and_preserves_source_inputs(self):
        report = profiles.plan(*self.inputs())
        tampered = deepcopy(report)
        tampered["profiles"]["current"].pop()
        with self.assertRaises(WorkflowInputError):
            profiles.export(*self.inputs(), tampered, "legacy", "policy")
        with self.assertRaises(WorkflowInputError):
            profiles.export(*self.inputs(), report, "other", "delivery")
        piece = profiles.export(*self.inputs(), report, "current", "delivery")
        piece["packs"]["a"]["cases"].clear()
        self.assertEqual(len(self.delivery["packs"]["a"]["cases"]), 2)

    def test_cli_installable_artifacts_and_fresh_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory)

            def put(name, obj):
                path = d / name
                path.write_text(json.dumps(obj), encoding="utf-8")
                return path

            def run(code, *args):
                p = subprocess.run(
                    [sys.executable, "-m", "constitutional_agent_testbench", *map(str, args)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(p.returncode, code, p.stderr)
                return json.loads(p.stderr if code == 2 else p.stdout)

            roster, delivered = put("roster", self.roster), put("delivered", self.delivery)
            current, legacy = put("current", self.after), put("legacy", self.before)
            catalog, req, plan = d / "catalog", d / "request", d / "plan"
            run(
                0,
                "profile-catalog",
                "--member",
                "legacy",
                legacy,
                "--member",
                "current",
                current,
                "--output",
                catalog,
            )
            run(
                0,
                "profile-request",
                roster,
                catalog,
                put("constraints", {"max_profiles": 2, "together": []}),
                "--output",
                req,
            )
            args = roster, delivered, catalog, req
            run(0, "profile-plan", *args, "--strict-exit", "--output", plan)
            run(0, "profile-verify", *args, plan, "--strict-exit")
            for component in profiles.COMPONENTS:
                run(
                    0,
                    "profile-export",
                    *args,
                    plan,
                    "--profile",
                    "current",
                    "--component",
                    component,
                    "--output",
                    d / (component + ".json"),
                )
            run(
                0,
                "joint-verify",
                d / "roster.json",
                d / "delivery.json",
                d / "policy.json",
                d / "qualification.json",
                "--strict-exit",
            )
            run(
                2,
                "profile-export",
                *args,
                plan,
                "--profile",
                "current",
                "--component",
                "delivery",
                "--output",
                delivered,
            )
            edited = put("edited", dict(json.loads(plan.read_bytes()), profiles={}))
            run(1, "profile-verify", *args, edited, "--strict-exit")
            run(
                2,
                "profile-export",
                *args,
                edited,
                "--profile",
                "current",
                "--component",
                "policy",
                "--output",
                d / "not-created",
            )
            self.assertFalse((d / "not-created").exists())
            restored = d / "restored"
            run(0, "profile-plan", *args, "--strict-exit", "--output", restored)
            self.assertEqual(plan.read_bytes(), restored.read_bytes())

    def test_masked_reason_decides_between_profiles_on_the_queued_fixture(self):
        queued = self.cases[1:]
        current = delivery_pair("current-consumer", self.before, self.after, queued)
        legacy = delivery_pair("legacy-consumer", self.after, self.before, queued)
        roster, delivery = scope(first=current, second=legacy)
        selection = profiles.request(roster, self.choices, {"max_profiles": 2, "together": []})
        report = profiles.plan(roster, delivery, self.choices, selection)
        self.assertEqual(report["profiles"], {"current": ["first"], "legacy": ["second"]})
        for pack in delivery["packs"].values():
            self.assertFalse(pack["cases"][0]["expected_passed"])
        self.assertEqual(report["minimum_profiles"], 2)
        constraint = profiles.request(
            roster, self.choices, {"max_profiles": 2, "together": [["first", "second"]]}
        )
        self.assertEqual(
            profiles.plan(roster, delivery, self.choices, constraint)["decision"], "uncovered_group"
        )
