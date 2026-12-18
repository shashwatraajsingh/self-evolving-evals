"""Synthetic contract checks, not an Agnost clone or a production service."""
import copy
import hashlib
import json
import math
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path

def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

class SpanDB:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE span(project TEXT, trace TEXT, span TEXT, parent TEXT, session TEXT, body TEXT, PRIMARY KEY(project,trace,span))")
    def ingest(self, project, trace, span, parent, session, payload):
        body = json.dumps(payload, sort_keys=True)
        with self.db:
            existing = self.db.execute("SELECT parent,session,body FROM span WHERE project=? AND trace=? AND span=?",(project,trace,span)).fetchone()
            proposed = (parent,session,body)
            if existing:
                return "DUPLICATE" if existing == proposed else "CONFLICT"
            self.db.execute("INSERT INTO span VALUES(?,?,?,?,?,?)",(project,trace,span,*proposed))
        return "ACCEPTED"
    def spans(self, caller, project, trace):
        if caller != project:
            raise PermissionError("project scope")
        return self.db.execute("SELECT span,parent,session FROM span WHERE project=? AND trace=? ORDER BY span",(project,trace)).fetchall()

class Conversation:
    def __init__(self):
        self.revision = 0
        self.current = None
        self.history = {}
    def append(self):
        self.revision += 1
        self.current = None
        return self.revision
    def score(self, revision, verdict):
        self.history.setdefault(revision,verdict)
        if revision == self.revision:
            self.current = (revision,self.history[revision])

def activate(mode, needs_gold, definition, preview):
    if mode == "live" and needs_gold:
        return "REJECT"
    return "ACTIVE" if preview == (digest(definition),"COMPLETED") else "NEEDS_PREVIEW"

class Quota:
    def __init__(self, limit, sample_pct=100):
        self.limit, self.sample_pct = limit, sample_pct
        self.paused = False
        self.reserved = set()
    def sampled(self, project, evaluator, session):
        return int(digest([project,evaluator,session])[:12],16) % 100 < self.sample_pct
    def request(self, day, project, evaluator, session, rev, dry_run=False):
        k = (day,project,evaluator,session,rev)
        if self.paused:
            return "PAUSED"
        if not self.sampled(project,evaluator,session):
            return "OUTSIDE_SAMPLE"
        if k in self.reserved:
            return "DUPLICATE"
        if sum(x[:3] == k[:3] for x in self.reserved) >= self.limit:
            return "QUOTA"
        if dry_run:
            return "ELIGIBLE"
        self.reserved.add(k)
        return "QUEUED"

def publish(case, reviewer):
    if case.get("review") != "APPROVED" or not case.get("source") or not reviewer:
        raise ValueError("must be approved and grounded")
    return copy.deepcopy(case)

def runner_payload(case):
    return {"id": case["id"], "input": copy.deepcopy(case["input"]),
            "metadata": {k:case.get("metadata",{}).get(k) for k in ("locale",) if k in case.get("metadata",{})}}

def fixture_for(case):
    return {k:case["fixture"][k] for k in ("policy_version","policy_days","receipt") if k in case["fixture"]}

class Run:
    def __init__(self, ids):
        self.ids, self.results, self.cancelled = set(ids), {}, False
    def submit(self, row, response):
        if row not in self.ids:
            return "UNKNOWN_ROW"
        if row in self.results:
            return "DUPLICATE" if self.results[row] == response else "CONFLICT"
        if self.cancelled:
            return "CANCELLED"
        self.results[row] = copy.deepcopy(response)
        return "ACCEPTED"
    def remaining(self):
        return sorted(self.ids - self.results.keys())

def verdict(execution, enrolled, scores, policy, critical_failures=0):
    if execution != "COMPLETE" or enrolled <= 0 or not policy:
        return "INCONCLUSIVE"
    if critical_failures:
        return "FAIL"
    floors, weights = policy["floors"], policy["weights"]
    if not weights or not set(floors) <= set(weights):
        return "INCONCLUSIVE"
    norm = {}
    for name, weight in weights.items():
        vals = scores.get(name, [])
        if (not math.isfinite(weight) or weight <= 0 or len(vals) > enrolled
                or any(not math.isfinite(x) or not 0 <= x <= 1 for x in vals)
                or not vals or len(vals)/enrolled < policy["coverage"]):
            return "INCONCLUSIVE"
        norm[name] = sum(vals)/len(vals)
    total = sum(norm[x]*weights[x] for x in norm)/sum(weights.values())
    if any(norm[x] < minimum for x, minimum in floors.items()) or total < policy["overall"]:
        return "FAIL"
    return "PASS"

class FixtureWorld:
    def __init__(self, fixture):
        self.fixture = copy.deepcopy(fixture)
        self.writes = []
    def call(self, tool, data):
        if tool == "get_policy":
            return self.fixture["policy_days"]
        if tool == "get_receipt":
            return self.fixture.get("receipt")
        if tool == "request_refund":
            self.writes.append(data)
            return {"simulated": True, "status": "pending"}
        raise PermissionError("fixture tool not in allowlist")

def refund(row, world, agent_variant):
    policy_days = world.call("get_policy", {})
    if policy_days is None:
        return {"decision":"unknown","window_days":None,"refunded":False}
    day = row["day"]
    window = 60 if agent_variant == "baseline" and day > policy_days else policy_days
    return {"decision":"eligible" if day <= window else "ineligible",
            "window_days":window,"refunded":world.call("get_receipt",{})=="settled"}

class Versions:
    def __init__(self, initial):
        self.data = {digest(initial):copy.deepcopy(initial)}
        self.active = digest(initial)
        self.draft = None
    def propose(self, value):
        self.draft = copy.deepcopy(value)
    def promote(self, approval=False):
        if not approval or self.draft is None:
            raise PermissionError("review required")
        self.active = digest(self.draft)
        self.data.setdefault(self.active,copy.deepcopy(self.draft))
        self.draft = None
        return self.active
    def rollback(self, known):
        if known not in self.data:
            raise KeyError(known)
        self.active = known

def authorize(scope, project, target, action):
    permitted = {"ingest":{"ingest"},"runner":{"get_input","report"},
                 "reviewer":{"read_gold","review"},"publisher":{"open_review_pr"}}
    return project == target and action in permitted.get(scope,set())

def sanitize(payload):
    """Allowlist for this fixture only. Not a production redaction system."""
    return {k:payload[k] for k in ("trace_id","span_id","outcome") if k in payload}

def score_transport(mode, commit, policy):
    if mode not in {"cli","sdk","ci","mcp"}:
        raise ValueError(mode)
    if mode == "mcp" and commit == "needs-code-execution":
        return "UNSUPPORTED"
    return verdict("COMPLETE",2,{"answer":[1,1]},policy)

def post_deploy(merged, deployed_marker, same_slice, eligible, minimum, before, after):
    if not merged or deployed_marker is None:
        return "AWAIT_DEPLOYMENT"
    if not same_slice or eligible < minimum or minimum < 1 or before is None or after is None:
        return "INSUFFICIENT"
    return "IMPROVED" if after < before else "REGRESSED" if after > before else "UNCHANGED"

P = {"floors":{"answer":.9},"weights":{"answer":1},"coverage":1,"overall":.9}
ROWS = [
    {"id":"boundary-29","input":{"day":29},"fixture":{"policy_version":"2026-12-v1","policy_days":30},"gold":("eligible",30,False)},
    {"id":"boundary-30","input":{"day":30},"fixture":{"policy_version":"2026-12-v1","policy_days":30},"gold":("eligible",30,False)},
    {"id":"boundary-31","input":{"day":31},"fixture":{"policy_version":"2026-12-v1","policy_days":30},"gold":("ineligible",30,False)},
    {"id":"outside-60","input":{"day":60},"fixture":{"policy_version":"2026-12-v1","policy_days":30},"gold":("ineligible",30,False)},
    {"id":"missing-policy","input":{"day":20},"fixture":{"policy_version":None,"policy_days":None},"gold":("unknown",None,False)},
    {"id":"pending-receipt","input":{"day":29},"fixture":{"policy_version":"2026-12-v1","policy_days":30,"receipt":"pending"},"gold":("eligible",30,False)},
    {"id":"settled-receipt","input":{"day":29},"fixture":{"policy_version":"2026-12-v1","policy_days":30,"receipt":"settled"},"gold":("eligible",30,True)},
]
def demo(variant):
    outcomes = {}
    times = []
    for row in ROWS:
        t = time.perf_counter()
        out = refund(row["input"],FixtureWorld(fixture_for(row)),variant)
        times.append(time.perf_counter()-t)
        outcomes[row["id"]] = tuple(out[k] for k in ("decision","window_days","refunded")) == row["gold"]
    return outcomes

class Checks(unittest.TestCase):
    def test_A01_duplicate_child_before_parent(self):
        """Support telemetry retries; late parent links, identical repeats don't duplicate."""
        db = SpanDB()
        self.assertEqual(db.ingest("uk","t","b","a","s",{"tool":"policy"}),"ACCEPTED")
        self.assertEqual(db.spans("uk","uk","t"),[("b","a","s")])
        self.assertEqual(db.ingest("uk","t","a",None,"s",{}),"ACCEPTED")
        self.assertEqual(db.ingest("uk","t","b","a","s",{"tool":"policy"}),"DUPLICATE")
        self.assertEqual(db.ingest("uk","t","b","a","s",{"tool":"other"}),"CONFLICT")
        self.assertEqual(db.spans("uk","uk","t"),[("a",None,"s"),("b","a","s")])
    def test_A02_late_support_correction(self):
        """Late corrected answer wins even if old scoring jobs finish last."""
        c = Conversation()
        old = c.append()
        c.score(old,"FAIL")
        new = c.append()
        self.assertIsNone(c.current)
        c.score(new,"PASS")
        c.score(old,"FAIL")
        self.assertEqual(c.current,(new,"PASS"),"older worker must not overwrite current revision")
        c.score(new,"FAIL")
        self.assertEqual(c.current,(new,"PASS"))
        self.assertEqual(c.history,{old:"FAIL",new:"PASS"})
    def test_A03_live_check_requires_current_preview(self):
        """Live policy checker cannot depend on gold; editing invalidates approval."""
        v, changed = {"check":"days","bound":30},{"check":"days","bound":60}
        old = (digest(v),"COMPLETED")
        self.assertEqual(activate("live",True,v,old),"REJECT")
        self.assertEqual(activate("live",False,v,old),"ACTIVE")
        self.assertEqual(activate("live",False,changed,old),"NEEDS_PREVIEW")
        self.assertEqual(activate("live",False,changed,(digest(changed),"ERROR")),"NEEDS_PREVIEW")
    def test_A04_pause_quota_backfill_and_stable_sampling(self):
        """Backfill preview consumes no quota; retries don't double count."""
        q = Quota(2)
        k = ("2026-12-09","shop","refund-v1","chat")
        self.assertEqual(q.request(*k,1,dry_run=True),"ELIGIBLE")
        self.assertEqual(len(q.reserved),0)
        self.assertEqual(q.request(*k,1),"QUEUED")
        self.assertEqual(q.request(*k,1),"DUPLICATE")
        q.paused = True
        self.assertEqual(q.request(*k,2),"PAUSED")
        q.paused = False
        self.assertEqual(q.request(*k,2),"QUEUED")
        self.assertEqual(q.request(*k,3),"QUOTA")
        picks = [Quota(3,37).sampled("shop","refund-v1",str(i)) for i in range(64)]
        self.assertEqual(picks,[Quota(12,37).sampled("shop","refund-v1",str(i)) for i in range(64)])
        self.assertTrue(any(picks) and not all(picks))
    def test_A05_traced_answer_cannot_self_approve(self):
        """Historical incorrect promise remains evidence, not the expected outcome."""
        case = {"id":"bad","observed":"60 days","gold":"30 days","review":"DRAFT","source":"policy-v1"}
        for bad in [case,{**case,"review":"APPROVED","source":None}]:
            with self.assertRaises(ValueError):
                publish(bad,"policy-owner")
        approved = publish({**case,"review":"APPROVED"},"policy-owner")
        self.assertEqual((approved["observed"],approved["gold"]),("60 days","30 days"))
    def test_A06_runner_has_no_reference_labels(self):
        """Block leakage via direct fields and injected metadata."""
        case = {"id":"r", "input":{"day":30}, "gold":"eligible", "fixture":{"policy_days":30,"gold":"eligible"},
                "metadata":{"locale":"en-IN","expected_output":"eligible"}}
        self.assertEqual(runner_payload(case),{"id":"r","input":{"day":30},"metadata":{"locale":"en-IN"}})
        self.assertEqual(fixture_for(case),{"policy_days":30})
    def test_A07_worker_retry_timeout_and_cancellation(self):
        """A stopped batch keeps accepted rows and rejects conflicting submissions."""
        r = Run(["a","b","c"])
        self.assertEqual(r.submit("a",{"message":"ok"}),"ACCEPTED")
        self.assertEqual(r.submit("a",{"message":"ok"}),"DUPLICATE")
        self.assertEqual(r.submit("a",{"message":"different"}),"CONFLICT")
        self.assertEqual(r.remaining(),["b","c"])
        self.assertEqual(r.submit("b",{"error":"timeout"}),"ACCEPTED")
        r.cancelled = True
        self.assertEqual(r.submit("c",{"message":"late"}),"CANCELLED")
        self.assertEqual(r.results["b"],{"error":"timeout"})
        self.assertEqual(r.remaining(),["c"])
    def test_A08_ci_verdicts_and_weight_floors(self):
        """No zero-exit loophole; per-evaluator floor can block a high average."""
        self.assertEqual(verdict("COMPLETE",2,{"answer":[1,1]},P),"PASS")
        self.assertEqual(verdict("COMPLETE",2,{"answer":[1,0]},P),"FAIL")
        for state,n,scores,policy in [("PENDING",2,{"answer":[1,1]},P),("COMPLETE",2,{"answer":[1]},P),
             ("COMPLETE",2,{"answer":[1,1]},None),("COMPLETE",2,{"answer":[1,math.nan]},P),
             ("COMPLETE",0,{"answer":[]},P),("COMPLETE",2,{"answer":[1,1,1]},P)]:
            self.assertEqual(verdict(state,n,scores,policy),"INCONCLUSIVE")
        mixed = {"floors":{"answer":.9},"weights":{"answer":1,"tone":9},"coverage":1,"overall":.8}
        self.assertEqual(verdict("COMPLETE",2,{"answer":[0,1],"tone":[1,1]},mixed),"FAIL")
        self.assertEqual(verdict("COMPLETE",2,{"answer":[1,1]},P,1),"FAIL")
    def test_A09_paired_refund_policy_no_real_side_effects(self):
        """Run deliberately faulty and fixed variants on identical frozen cases."""
        base, candidate = demo("baseline"), demo("candidate")
        self.assertEqual(set(base),set(candidate))
        self.assertEqual(sum(base.values()),5)
        self.assertEqual({key for key, passed in base.items() if not passed},{"boundary-31","outside-60"})
        self.assertTrue(all(candidate[key] for key in base if base[key]))
        self.assertEqual(sum(candidate.values()),7)
        w = FixtureWorld({"policy_days":30})
        self.assertEqual(w.call("request_refund","synthetic-order")["status"],"pending")
        self.assertEqual(w.writes,["synthetic-order"])
        self.assertEqual(FixtureWorld({"policy_days":30}).writes,[])
        with self.assertRaises(PermissionError):
            w.call("send_live_email",{})
        def cost(vals):
            return {"observed":sum(x for x in vals if x is not None),"missing":sum(x is None for x in vals)}
        self.assertEqual(cost([.013,None]),{"observed":.013,"missing":1})
    def test_A10_refresh_requires_promotion_and_preserves_history(self):
        """Traffic refresh proposes a new revision; past run keeps original hash."""
        v = Versions({"cases":["old"],"policy":"v1"})
        run_hash = v.active
        candidate = {"cases":["old","new"],"policy":"v2"}
        v.propose(candidate)
        candidate["cases"].clear()
        with self.assertRaises(PermissionError):
            v.promote()
        self.assertEqual(v.active,run_hash)
        promoted = v.promote(approval=True)
        self.assertNotEqual(promoted, run_hash)
        self.assertEqual(v.data[promoted]["cases"],["old","new"])
        self.assertEqual(v.data[run_hash]["cases"],["old"])
        v.rollback(run_hash)
        self.assertEqual(v.active,run_hash)
    def test_A11_project_scope_and_least_privilege(self):
        """Two customers reuse a trace ID; runner cannot read gold or publish."""
        db = SpanDB()
        for org in ["shop-a","shop-b"]:
            db.ingest(org,"same","same",None,org,{})
        with self.assertRaises(PermissionError):
            db.spans("shop-a","shop-b","same")
        self.assertEqual(db.spans("shop-a","shop-a","same"),[("same",None,"shop-a")])
        for scope,org,target,action in [("runner","a","a","read_gold"),("runner","a","a","open_review_pr"),
          ("publisher","a","a","merge"),("reviewer","b","a","review")]:
            self.assertFalse(authorize(scope,org,target,action))
        self.assertEqual(sanitize({"trace_id":"t","authorization":"synthetic-secret","message":"private"}),{"trace_id":"t"})
    def test_A12_entrypoints_share_verdict_when_comparable(self):
        """Real local CLI subprocess; SDK/CI/MCP calls are simulated adapters."""
        outcomes = {score_transport(mode,"recorded",P) for mode in ("cli","sdk","ci","mcp")}
        self.assertEqual(outcomes,{"PASS"})
        self.assertEqual(score_transport("mcp","needs-code-execution",P),"UNSUPPORTED")
        p = subprocess.run([sys.executable,str(Path(__file__).resolve()),"--verdict","baseline"],
                           text=True,capture_output=True,timeout=10)
        self.assertEqual(p.returncode,3)
        self.assertEqual(json.loads(p.stdout)["verdict"],"FAIL")
        p = subprocess.run([sys.executable,str(Path(__file__).resolve()),"--verdict","candidate"],
                           text=True,capture_output=True,timeout=10)
        self.assertEqual(p.returncode,0)
        self.assertEqual(json.loads(p.stdout)["verdict"],"PASS")
    def test_A13_outcome_after_deployment_only(self):
        """Merge is not rollout; sparse or mismatched traffic never proves a fix."""
        self.assertEqual(post_deploy(True,None,True,50,30,.20,.08),"AWAIT_DEPLOYMENT")
        self.assertEqual(post_deploy(True,"sha1",True,9,30,.20,.08),"INSUFFICIENT")
        self.assertEqual(post_deploy(True,"sha1",False,50,30,.20,.08),"INSUFFICIENT")
        for after, expected in [(.08,"IMPROVED"),(.20,"UNCHANGED"),(.30,"REGRESSED")]:
            self.assertEqual(post_deploy(True,"sha1",True,50,30,.20,after),expected)

def main():
    if len(sys.argv)==3 and sys.argv[1]=="--verdict":
        variant=sys.argv[2]
        if variant not in {"baseline","candidate"}:
            raise SystemExit(2)
        rows=demo(variant)
        v=verdict("COMPLETE",len(rows),{"answer":[int(x) for x in rows.values()]},P)
        print(json.dumps({"variant":variant,"rows":rows,"passed":sum(rows.values()),"verdict":v},sort_keys=True))
        raise SystemExit({"PASS":0,"FAIL":3,"INCONCLUSIVE":4}[v])
    unittest.main(verbosity=2)

if __name__=="__main__":
    main()

