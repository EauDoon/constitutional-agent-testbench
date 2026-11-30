"""Contract evolution using the checked-in synthetic release fixtures only."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from constitutional_agent_testbench import campaign, continuity, succession
from constitutional_agent_testbench.workflow import WorkflowInputError


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def example(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def campaign_run(before, after, cohorts):
    state = campaign.create_campaign(before, after, {"campaign_id": next(iter(cohorts))})
    for name, suite in cohorts.items():
        state = campaign.enroll_campaign(state, name, suite)
    pin = campaign.freeze_campaign(state)
    state = pin
    for name in cohorts:
        state = campaign.run_campaign(state, name)
    return pin, state


class SuccessionTests(unittest.TestCase):
    def setUp(self):
        self.before = example("release-approval/policy-before.json")
        self.after = example("release-approval/policy-after.json")
        self.challenge = example("definition-review/challenge-suite.json")
        self.previous = campaign_run(self.before, self.after, {"previous": self.challenge})
        self.current = campaign_run(self.after, self.before, {"current": self.challenge})
        self.anchors = [{"source_cohort": "previous", "source_case": case["case_id"],
                         "rule_id": "status-approved", "target_cohort": "current"} for case in self.challenge["cases"]]
        self.binding = continuity.contract(*self.previous, {"anchors": self.anchors})
        self.inputs = (*self.previous, *self.current, self.binding)
        audit = continuity.audit(*self.inputs)
        self.intent = {"predecessor_digest": audit["contract_digest"], "current_plan": audit["current_plan"],
                       "operator": "release-owner", "amendments": []}
        for anchor, case in zip(self.anchors, self.challenge["cases"], strict=True):
            # Independent release decision: the status loses its conditional approval.
            # A nonempty queue was blocked even when conditional status was allowed.
            self.intent["amendments"].append({"anchor": anchor,
                "rule_reasons": ["RULE_SATISFIED","VALUE_NOT_ALLOWED"],
                "case_verdicts": [not bool(case["response"]["queued_actions"]), False],
                "rationale": "Release review retires conditional status."})

    def test_exactly_declared_transitions_and_native_backward_compatibility(self):
        report = succession.review(*self.inputs, self.intent)
        self.assertTrue(report["ready"])
        successor = succession.issue(*self.inputs, self.intent, report)
        self.assertTrue(succession.verify(*self.inputs, self.intent, report, successor)["verified"])
        self.assertTrue(continuity.audit(*self.current, *self.current, successor)["retained"])
        self.assertFalse(continuity.audit(*self.inputs)["retained"])
        self.assertEqual(len(successor["anchors"]), len(self.binding["anchors"]))
        for old, new in zip(self.binding["anchors"], successor["anchors"], strict=True):
            self.assertEqual(old["expectations_digest"], new["expectations_digest"])
            self.assertEqual(old["response_digest"], new["response_digest"])
        self.assertNotIn("approved-with-conditions", json.dumps(report))

    def test_no_partially_declared_or_blanket_approvals(self):
        partial = deepcopy(self.intent)
        partial["amendments"].pop()
        wrong = deepcopy(self.intent)
        wrong["amendments"][1]["case_verdicts"][0] = True
        for intent, issue in ((partial, "change_undeclared"), (wrong, "declared_transition_mismatch")):
            report = succession.review(*self.inputs, intent)
            self.assertFalse(report["ready"])
            self.assertIn(issue,report["anchors"][1]["issues"])
            with self.assertRaises(WorkflowInputError):
                succession.issue(*self.inputs, intent, report)
            self.assertFalse(succession.verify(*self.inputs, intent, report, self.binding)["verified"])

    def test_intent_shape_and_pin_binding(self):
        for k in ("current_plan", "predecessor_digest"):
            with self.assertRaises(WorkflowInputError):
                succession.review(*self.inputs, dict(self.intent, **{k: "0"*64}))
        m = self.intent["amendments"][0]
        for edits in ([m,m], [dict(m,case_verdicts=[1, False])], [dict(m,rule_reasons=["UNKNOWN",None])],
                      [dict(m,rationale=" ")], [dict(m,anchor=dict(m["anchor"],target_cohort="previous"))]):
            with self.assertRaises(WorkflowInputError):
                succession.review(*self.inputs, dict(self.intent, amendments=edits))

    def test_missing_fixture_changed_oracle_and_lost_obligation_stay_blocked(self):
        changed = deepcopy(self.challenge)
        del changed["cases"][0]["expected_rules"]
        missing = example("definition-review/initial-suite.json")
        for before, after, suite, issue in ((self.after,self.before,missing,"missing"),
                                             (self.after,self.before,changed,"different_expectations"),
                                             (self.before,self.before,self.challenge,"current_rule_unwitnessed")):
            current = campaign_run(before,after,{"current":suite})
            args = (*self.previous,*current,self.binding)
            intent = dict(self.intent,current_plan=current[0]["plan_digest"])
            report = succession.review(*args,intent)
            self.assertIn(issue,report["anchors"][0]["issues"])
            self.assertFalse(report["ready"])

    def test_preserve_unamended_anchor_when_changing_only_masked_verdict(self):
        after = deepcopy(self.after)
        after["rules"] = [rule for rule in after["rules"] if rule["rule_id"] != "queue-empty"]
        current = campaign_run(self.before, after, {"current":self.challenge})
        args = (*self.previous,*current,self.binding)
        change = dict(self.intent["amendments"][1], rule_reasons=["VALUE_NOT_ALLOWED","RULE_SATISFIED"],
                      case_verdicts=[False,True], rationale="Review independently admits the queued example.")
        intent = dict(self.intent,current_plan=current[0]["plan_digest"], amendments=[change])
        report = succession.review(*args,intent)
        self.assertTrue(report["ready"])
        self.assertIsNone(report["anchors"][0]["rationale"])
        self.assertEqual(report["anchors"][1]["rationale"],change["rationale"])
        extra = dict(intent, amendments=[change,self.intent["amendments"][0]])
        self.assertIn("amendment_without_change",succession.review(*args,extra)["anchors"][0]["issues"])

    def test_duplicate_source_selections_cannot_silently_collapse(self):
        dup = deepcopy(self.challenge)
        duplicate = dict(dup["cases"][0],case_id=dup["cases"][0]["case_id"]+"-copy")
        dup["cases"].append(duplicate)
        previous = campaign_run(self.before,self.after,{"previous":dup})
        anchors = [self.anchors[0],dict(self.anchors[0],source_case=duplicate["case_id"])]
        contract = continuity.contract(*previous,{"anchors":anchors})
        current = campaign_run(self.before,self.after,{"current":self.challenge})
        args = (*previous,*current,contract)
        audit = continuity.audit(*args)
        report = succession.review(*args, dict(self.intent, predecessor_digest=audit["contract_digest"],
                                       current_plan=audit["current_plan"], amendments=[]))
        self.assertFalse(report["ready"])
        self.assertIn("successor_anchor_collision",report["anchors"][1]["issues"])

        # Retaining both IDs permits issuance without collapsing either obligation.
        new = campaign_run(self.before,self.after,{"current":dup})
        args = (*previous,*new,contract)
        audit = continuity.audit(*args)
        complete = succession.review(*args,dict(self.intent, predecessor_digest=audit["contract_digest"],
                                             current_plan=audit["current_plan"], amendments=[]))
        self.assertTrue(complete["ready"])
        self.assertEqual([row["successor"]["source_case"] for row in complete["anchors"]],
                         [row["source_case"] for row in anchors])

    def test_replay_catches_stale_review_report_intent_and_issued_contract(self):
        report = succession.review(*self.inputs, self.intent)
        successor = succession.issue(*self.inputs, self.intent, report)
        finding = campaign.campaign_findings(self.current[1])["findings"][0]
        updated = campaign.review_campaign(self.current[1],dict(finding_id=finding["id"],reviewer="reviewer",
                            disposition="accept",rationale="Example reviewed.",previous=None))
        with self.assertRaises(WorkflowInputError):
            succession.issue(*self.previous,self.current[0],updated,self.binding,self.intent,report)
        edited = deepcopy(self.intent)
        edited["amendments"][0]["rationale"] += " Revised."
        self.assertFalse(succession.verify(*self.inputs,edited,report,successor)["verified"])
        with self.assertRaises(WorkflowInputError):
            succession.issue(*self.inputs,self.intent,dict(report,operator="other"))
        incomplete = deepcopy(successor)
        incomplete["anchors"].pop()
        self.assertFalse(succession.verify(*self.inputs,self.intent,report,incomplete)["verified"])

    def test_public_cli_positive_negative_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def put(name, obj):
                p = root/name
                p.write_text(json.dumps(obj),encoding="utf-8")
                return p
            def cli(code, *args):
                p = subprocess.run([sys.executable,"-m","constitutional_agent_testbench",*map(str,args)],
                                   capture_output=True,text=True,check=False)
                self.assertEqual(p.returncode,code,p.stderr)
                return json.loads(p.stderr if code==2 else p.stdout)
            args = [put(str(i), value) for i,value in enumerate(self.inputs)]
            intent = put("intent",self.intent)
            review, successor = root/"review",root/"successor"
            cli(0,"succession-review",*args,intent,"--strict-exit","--output",review)
            cli(0,"succession-issue",*args,intent,review,"--output",successor)
            cli(0,"succession-verify",*args,intent,review,successor,"--strict-exit")
            cli(0,"continuity-audit",*args[2:4],*args[2:4],successor,"--strict-exit")
            cli(1,"continuity-audit",*args,"--strict-exit")
            cli(2,"succession-issue",*args,intent,review,"--output",args[-1])
            put("intent",dict(self.intent,amendments=[]))
            cli(1,"succession-verify",*args,intent,review,successor,"--strict-exit")
            cli(1,"succession-review",*args,intent,"--strict-exit","--output",review)
            cli(2,"succession-issue",*args,intent,review,"--output",root/"blocked")
            self.assertFalse((root/"blocked").exists())
