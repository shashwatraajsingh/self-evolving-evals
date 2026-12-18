"""Deliberately break one invariant at a time; the mapped test must fail."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE / 'verify_eval_contract.py').read_text()
MUTANTS = [
    ('ignore conflicting duplicate', 'return "DUPLICATE" if existing == proposed else "CONFLICT"', 'return "DUPLICATE"', 'test_A01_duplicate_child_before_parent'),
    ('let late score overwrite newer score', 'if revision == self.revision:', 'if True:', 'test_A02_late_support_correction'),
    ('allow gold-dependent live evals', 'if mode == "live" and needs_gold:', 'if False:', 'test_A03_live_check_requires_current_preview'),
    ('allow draft and unsourced golden rows', 'if case.get("review") != "APPROVED" or not case.get("source") or not reviewer:', 'if False:', 'test_A05_traced_answer_cannot_self_approve'),
    ('expose expected output via metadata', 'for k in ("locale",) if k in', 'for k in ("locale","expected_output") if k in', 'test_A06_runner_has_no_reference_labels'),
    ('treat missing scoring policy as pass', 'if execution != "COMPLETE" or enrolled <= 0 or not policy:', 'if not policy:\n        return "PASS"\n    if execution != "COMPLETE" or enrolled <= 0:', 'test_A08_ci_verdicts_and_weight_floors'),
    ('allow gold access for a runner', '"runner":{"get_input","report"}','"runner":{"get_input","report","read_gold"}','test_A11_project_scope_and_least_privilege'),
    ('treat merge as deployment', 'if not merged or deployed_marker is None:', 'if not merged:', 'test_A13_outcome_after_deployment_only'),
]
results = []
with tempfile.TemporaryDirectory() as tmp:
    for name, old, new, test in MUTANTS:
        assert SOURCE.count(old) == 1, name
        path = Path(tmp) / 'mutant.py'
        path.write_text(SOURCE.replace(old,new,1))
        outcome = subprocess.run([sys.executable,str(path),'Checks.'+test],capture_output=True,text=True,timeout=10)
        caught = outcome.returncode == 1 and 'FAIL: '+test in outcome.stderr and 'AssertionError' in outcome.stderr
        results.append({"mutation":name,"test":test,"caught":caught})
print(json.dumps(results, indent=2))
raise SystemExit(int(not all(row["caught"] for row in results)))
