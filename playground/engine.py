"""Browser-safe adapter around the original deterministic Python harness."""
from copy import deepcopy
import json
from verify_eval_contract import (
    Conversation, FixtureWorld, P, ROWS, Run, Versions, digest,
    fixture_for, publish, refund, runner_payload, verdict,
)


def make_case(day, window, receipt):
    if type(day) is not int or not 0 <= day <= 365:
        raise ValueError("Elapsed days must be a whole number from 0 to 365.")
    if window is not None and (type(window) is not int or not 1 <= window <= 365):
        raise ValueError("Policy window must be a whole number from 1 to 365 or missing.")
    if receipt not in (None, "pending", "settled"):
        raise ValueError("Invalid receipt status.")
    fixture = {"policy_version": "playground-policy-v1", "policy_days": window, "receipt": receipt}
    return {"id": "visitor-" + digest([day, window, receipt])[:10],
            "input": {"day": day}, "fixture": fixture}


def expected(case):
    day, window, receipt = case["input"]["day"], case["fixture"]["policy_days"], case["fixture"]["receipt"]
    if window is None:
        return {"decision": "unknown", "window_days": None, "refunded": False}
    return {"decision": "eligible" if day <= window else "ineligible",
            "window_days": window, "refunded": receipt == "settled"}


def execute(case, variant):
    if variant not in ("baseline", "candidate"):
        raise ValueError("Unknown agent variant.")
    # The runner receives only permitted input and synthetic fixture, never gold.
    runner_input = runner_payload(case)["input"]
    world = FixtureWorld(fixture_for(case))
    return refund(runner_input, world, variant)


def observe(day, window, receipt):
    case = make_case(day, window, receipt)
    outputs = {variant: execute(case, variant) for variant in ("baseline", "candidate")}
    return {"case": case, "outputs": outputs, "source": "Synthetic policy: " +
            ("no policy found" if window is None else f"{window}-day refund window") +
            f"; receipt: {receipt or 'none'}"}


def approve(case, label):
    if case != make_case(case["input"]["day"], case["fixture"]["policy_days"], case["fixture"]["receipt"]):
        raise ValueError("Case changed. Reproduce it first.")
    truth = expected(case)
    if label != truth:
        raise ValueError("The label does not match the policy and receipt. Review the evidence.")
    return publish({**case, "gold": truth, "review": "APPROVED",
                    "source": "playground-policy-v1", "observed": execute(case, "baseline")},
                   "visitor-reviewer")


def freeze_and_run(approved=None):
    # Revalidate caller-provided data; a forged approval cannot change the reference.
    initial = {"cases": deepcopy(ROWS), "policy": deepcopy(P)}
    versions = Versions(initial)
    original_hash = versions.active
    if approved is not None:
        clean = make_case(approved["input"]["day"], approved["fixture"]["policy_days"], approved["fixture"]["receipt"])
        if approved != approve(clean, approved.get("gold")):
            raise ValueError("Case is not an intact, reviewed fixture.")
        versions.propose({"cases": initial["cases"] + [approved], "policy": deepcopy(P)})
        versions.promote(approval=True)
    frozen_hash = versions.active
    rows = versions.data[frozen_hash]["cases"]
    reference = lambda row: dict(zip(("decision", "window_days", "refunded"), row["gold"])) if isinstance(row["gold"], tuple) else row["gold"]
    results = {}
    for variant in ("baseline", "candidate"):
        run = Run([row["id"] for row in rows])
        detail = []
        for row in rows:
            actual, gold = execute(row, variant), reference(row)
            passed = actual == gold
            run.submit(row["id"], {"actual": actual, "pass": passed})
            detail.append({"id": row["id"], "input": row["input"], "fixture": row["fixture"],
                           "expected": gold, "actual": actual, "pass": passed})
        critical = sum(not item["pass"] for item in detail if item["id"].startswith("visitor-"))
        results[variant] = {"passed": sum(item["pass"] for item in detail), "total": len(detail),
                            "verdict": verdict("COMPLETE" if not run.remaining() else "PENDING", len(rows),
                                               {"answer": [int(item["pass"]) for item in detail]}, P, critical),
                            "critical_failures": critical, "snapshot": frozen_hash, "rows": detail}
    return {"original_hash": original_hash, "snapshot": frozen_hash,
            "original_count": len(versions.data[original_hash]["cases"]),
            "count": len(rows), "results": results,
            "limits": "Synthetic deterministic agents and public regression fixtures; not live-model or unseen-holdout evidence."}


class BrokenConversation(Conversation):
    """Exact freshness-check mutation from verify_negative_controls.py."""
    def score(self, revision, verdict):
        self.history.setdefault(revision, verdict)
        self.current = (revision, self.history[revision])


def race(order, assertion):
    if order not in ("late", "early", "no-duplicate") or assertion not in ("immediate", "final"):
        raise ValueError("Unknown race configuration.")
    broken, fixed = BrokenConversation(), Conversation()
    timeline = []
    def event(name, fn):
        for c in (broken, fixed):
            fn(c)
        timeline.append({"event": name, "broken": broken.current, "fixed": fixed.current,
                         "expected": fixed.current, "same": broken.current == fixed.current})
    event("Revision 1 scored FAIL", lambda c: (c.append(), c.score(1, "FAIL")))
    event("Answer corrected to revision 2", lambda c: c.append())
    if order == "early":
        event("Old revision 1 result arrives", lambda c: c.score(1, "FAIL"))
        event("Revision 2 scored PASS", lambda c: c.score(2, "PASS"))
    else:
        event("Revision 2 scored PASS", lambda c: c.score(2, "PASS"))
        event("Old revision 1 result arrives", lambda c: c.score(1, "FAIL"))
    if order != "no-duplicate":
        event("Conflicting revision 2 duplicate", lambda c: c.score(2, "FAIL"))
    tested = [x for x in timeline if x["event"].startswith("Old")] if assertion == "immediate" else timeline[-1:]
    return {"order": order, "assertion": assertion, "timeline": timeline,
            "broken_test": "PASS" if all(x["same"] for x in tested) else "FAIL",
            "fixed_test": "PASS", "transient_mismatch": any(not x["same"] for x in timeline)}


def dispatch(request_json):
    request = json.loads(request_json)
    action, args = request["action"], request.get("args", {})
    functions = {"observe": observe, "approve": approve, "run": freeze_and_run, "race": race}
    if action not in functions:
        raise ValueError("Unsupported experiment.")
    return json.dumps(functions[action](**args), sort_keys=True)
