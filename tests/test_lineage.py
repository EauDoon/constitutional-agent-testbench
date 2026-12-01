"""Consumer path and checkpoint recovery using only shipped release fixtures."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from constitutional_agent_testbench import campaign, continuity, lineage, succession
from constitutional_agent_testbench.workflow import WorkflowInputError


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def read(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def make_revision(name, before, after, suite):
    state = campaign.create_campaign(before, after, {"campaign_id":name})
    pin = campaign.freeze_campaign(campaign.enroll_campaign(state, "critical", suite))
    return pin, campaign.run_campaign(pin, "critical")


def decision(previous, current, contract, reverse):
    args = (*previous, *current, contract)
    audit = continuity.audit(*args)
    # Declare the intended status direction independently. A queued release remains denied.
    amendments = []
    if reverse is not None:
        for anchor in contract["request"]["anchors"]:
            clean = anchor["source_case"] == "conditional-status"
            amendments.append(dict(anchor=anchor, rule_reasons=(["RULE_SATISFIED","VALUE_NOT_ALLOWED"] if reverse
                                   else ["VALUE_NOT_ALLOWED","RULE_SATISFIED"]),
                                   case_verdicts=([clean,False] if reverse else [False,clean]),
                                   rationale="Release fixture policy decision."))
    intent = dict(predecessor_digest=audit["contract_digest"], current_plan=audit["current_plan"],
                  operator="release-owner", amendments=amendments)
    report = succession.review(*args, intent)
    successor = succession.issue(*args, intent, report)
    return intent, report, successor


class LineageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        before, after = (read(f"release-approval/policy-{v}.json") for v in ("before","after"))
        fixtures = read("definition-review/challenge-suite.json")
        cls.a, cls.b, cls.c = (make_revision(n,old,new,fixtures) for n,old,new in (
            ("a",before,after),("b",after,before),("c",before,after)))
        anchors = [dict(source_cohort="critical",source_case=c["case_id"],target_cohort="critical",rule_id="status-approved")
                   for c in fixtures["cases"]]
        cls.root = continuity.contract(*cls.a, {"anchors":anchors})
        cls.ab = decision(cls.a, cls.b, cls.root, True)
        cls.bc = decision(cls.b, cls.c, cls.ab[2], False)
        cls.ac = decision(cls.a, cls.c, cls.root, None)
        cls.origin = lineage.start(*cls.a, cls.root)
        cls.prefix = lineage.append(cls.origin, *cls.b, *cls.ab)
        cls.full = lineage.append(cls.prefix, *cls.c, *cls.bc)
        cls.short = lineage.append(cls.origin, *cls.c, *cls.ac)
        cls.selection = lineage.select(*cls.a, cls.root, [cls.ab[1],cls.bc[1]], *cls.c, cls.bc[2])

    def test_independent_pins_native_delivery_and_direct_shortcut(self):
        self.assertEqual(self.ac[2], self.bc[2])
        self.assertEqual(self.selection["reviews"],[fingerprint(self.ab[1]),fingerprint(self.bc[1])])
        report = lineage.check(self.full,self.selection)
        self.assertEqual(report["verified_reviews"],self.selection["reviews"])
        self.assertEqual(report["last_verified"]["contract"],fingerprint(self.bc[2]))
        self.assertTrue(report["verified"])
        self.assertEqual(lineage.deliver(self.full,self.selection),self.bc[2])
        self.assertEqual(lineage.check(self.short,self.selection)["reason"],"review_pin_mismatch")
        with self.assertRaises(WorkflowInputError):
            lineage.deliver(self.short,self.selection)
        self.assertTrue(succession.verify(*self.a,*self.c,self.root,*self.ac)["verified"])

    def test_missing_or_corrupt_last_decision_recovers_clean_prefix(self):
        wrong = deepcopy(self.full)
        wrong["hops"][1]["intent"]["amendments"][0]["rationale"] += " Altered."
        broken = deepcopy(self.full)
        del broken["hops"][1]["contract"]
        for archive, reason in ((self.prefix,"missing_hop"),(wrong,"invalid_hop"),(broken,"invalid_hop")):
            report = lineage.check(archive,self.selection)
            self.assertFalse(report["verified"])
            self.assertEqual(report["reason"], reason)
            self.assertEqual(report["verified_hops"],1)
            self.assertEqual(report["last_verified"]["plan"],self.b[0]["plan_digest"])
            restored = lineage.recover(archive,self.selection)
            self.assertEqual(restored,self.prefix)
            self.assertEqual(lineage.append(restored,*self.c,*self.bc),self.full)
            with self.assertRaises(WorkflowInputError):
                lineage.deliver(archive,self.selection)
        with self.assertRaises(WorkflowInputError):
            lineage.append(wrong,*self.c,*self.bc)

    def test_authorized_shorter_prefix_cannot_deliver_unselected_suffix(self):
        selected = lineage.select(*self.a,self.root,[self.ab[1]],*self.b,self.ab[2])
        self.assertEqual(lineage.check(self.full,selected)["reason"],"unselected_suffix")
        recovered = lineage.recover(self.full,selected)
        self.assertEqual(recovered,self.prefix)
        self.assertEqual(lineage.deliver(recovered,selected),self.ab[2])
        zero = lineage.select(*self.a,self.root,[],*self.a,self.root)
        self.assertEqual(lineage.deliver(self.origin,zero),self.root)
        self.assertEqual(lineage.check(self.prefix,zero)["reason"],"unselected_suffix")

    def test_wrong_or_invalid_endpoint_cannot_supply_prefix(self):
        for role, reason in (("origin","origin_pin_mismatch"),("destination","destination_pin_mismatch")):
            wrong = deepcopy(self.selection)
            wrong[role]["checkpoint"] = "0"*64
            self.assertEqual(lineage.check(self.full,wrong)["reason"],reason)
            with self.assertRaises(WorkflowInputError):
                lineage.recover(self.full,wrong)
        invalid = deepcopy(self.full)
        invalid["origin"]["contract"]["anchors"].pop()
        self.assertEqual(lineage.check(invalid,self.selection)["reason"], "invalid_origin")
        with self.assertRaises(WorkflowInputError):
            lineage.recover(invalid,self.selection)
        with self.assertRaises(WorkflowInputError):
            lineage.start(*self.a,[])
        with self.assertRaises(WorkflowInputError):
            lineage.start(*self.a,invalid["origin"]["contract"])

    def test_reordered_duplicate_modified_and_missing_reviews_fail(self):
        for hops in (list(reversed(self.full["hops"])), [self.full["hops"][0]]*2, [{}]):
            archive = dict(self.full,hops=hops)
            self.assertFalse(lineage.check(archive,self.selection)["verified"])
        altered = deepcopy(self.full)
        altered["hops"][1]["review"]["operator"] = "other"
        self.assertEqual(lineage.check(altered,self.selection)["reason"],"review_pin_mismatch")
        # Independently choosing a forged review hash still cannot satisfy native replay.
        matching = deepcopy(self.selection)
        matching["reviews"][1] = fingerprint(altered["hops"][1]["review"])
        self.assertEqual(lineage.check(altered,matching)["reason"],"invalid_hop")
        with self.assertRaises(WorkflowInputError):
            lineage.append(self.prefix,*self.c,*self.ac)

    def test_bounds_and_strict_shape(self):
        with self.assertRaises(WorkflowInputError):
            lineage.select(*self.a,self.root,[{"ready":False}],*self.c,self.bc[2])
        for change in ({"selection_version":"2"}, {"reviews":["abc"]}, {"reviews":[self.selection["reviews"][0]]*9},
                       {"origin": dict(self.selection["origin"],plan=False)}):
            with self.assertRaises(WorkflowInputError):
                lineage.check(self.full,dict(self.selection,**change))
        with self.assertRaises(WorkflowInputError):
            lineage.check(dict(self.full,lineage_version="2"),self.selection)
        with self.assertRaises(WorkflowInputError):
            lineage.append(dict(self.full,hops=self.full["hops"]*4),*self.c,*self.bc)
        copied = lineage.deliver(self.full,self.selection)
        copied["anchors"].clear()
        self.assertTrue(lineage.check(self.full,self.selection)["verified"])

    def test_installed_cli_gate_recover_and_resubmit(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            def put(name,obj):
                path = base/name
                path.write_text(json.dumps(obj),encoding="utf-8")
                return path
            def cli(code,*args):
                p = subprocess.run([sys.executable,"-m","constitutional_agent_testbench",*map(str,args)],
                                   capture_output=True,text=True,check=False)
                self.assertEqual(p.returncode,code,p.stderr)
                return json.loads(p.stderr if code==2 else p.stdout)
            origin = [put("ap",self.a[0]),put("ar",self.a[1]),put("root",self.root)]
            final = [put("cp",self.c[0]),put("cr",self.c[1]),put("end",self.bc[2])]
            pins = base/"pins"
            cli(0,"lineage-select",*origin,put("decisions",[self.ab[1],self.bc[1]]),*final,"--output",pins)
            archive = base/"genesis"
            cli(0,"lineage-start",*origin,"--output",archive)
            broken = deepcopy(self.full)
            broken["hops"][1]["contract"]["anchors"].clear()
            damaged = put("damaged",broken)
            cli(1,"lineage-check",damaged,pins,"--strict-exit")
            cli(2,"lineage-deliver",damaged,pins,"--output",base/"premature")
            self.assertFalse((base/"premature").exists())
            cli(2,"lineage-recover",damaged,pins,"--output",damaged)
            fixed = base/"fixed"
            cli(0,"lineage-recover",damaged,pins,"--output",fixed)
            restored = base/"restored"
            cli(0,"lineage-append",fixed,*final[:2],put("intent",self.bc[0]),put("review",self.bc[1]),
                final[-1],"--output",restored)
            self.assertTrue(cli(0,"lineage-check",restored,pins,"--strict-exit")["verified"])
            self.assertEqual(cli(0,"lineage-deliver",restored,pins),self.bc[2])
