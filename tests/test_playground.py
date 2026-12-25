import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "playground"))
from engine import approve, freeze_and_run, observe, race


class Playground(unittest.TestCase):
    def test_original(self):
        result = freeze_and_run()
        self.assertEqual(result["count"], 7)
        self.assertEqual(result["snapshot"], result["original_hash"])
        self.assertEqual([(v["passed"],v["verdict"]) for v in result["results"].values()], [(5,"FAIL"),(7,"PASS")])

    def test_full_regression(self):
        response = observe(31,30,None)
        self.assertEqual(response["outputs"]["baseline"]["decision"],"eligible")
        self.assertEqual(response["outputs"]["candidate"]["decision"],"ineligible")
        with self.assertRaises(ValueError):
            approve(response["case"],response["outputs"]["baseline"])
        approved = approve(response["case"],response["outputs"]["candidate"])
        run = freeze_and_run(approved)
        self.assertEqual(run["count"],8)
        self.assertEqual(run["original_count"],7)
        self.assertNotEqual(run["snapshot"],run["original_hash"])
        for v in run["results"].values():
            self.assertEqual(v["snapshot"],run["snapshot"])
        self.assertEqual(run["results"]["baseline"]["critical_failures"],1)
        self.assertEqual(run["results"]["candidate"]["verdict"],"PASS")
        self.assertEqual(freeze_and_run()["count"],7)
        with self.assertRaises(ValueError):
            freeze_and_run({**approved,"review":"DRAFT"})

    def test_changed_inputs(self):
        self.assertEqual(observe(20, None, "settled")["outputs"]["candidate"]["decision"],"unknown")
        self.assertEqual(observe(30,30,"settled")["outputs"]["candidate"]["refunded"],True)
        self.assertEqual(observe(61,30,None)["outputs"]["baseline"]["decision"],"ineligible")
        with self.assertRaises(ValueError):
            observe(-1,30,None)

    def test_stale_worker(self):
        final = race("late","final")
        self.assertEqual(final["broken_test"],"PASS")
        self.assertTrue(final["transient_mismatch"])
        self.assertEqual(race("late","immediate")["broken_test"],"FAIL")
        self.assertEqual(race("early","immediate")["broken_test"],"FAIL")
        self.assertEqual(race("no-duplicate","final")["broken_test"],"FAIL")
        self.assertEqual(race("late","immediate")["fixed_test"],"PASS")

if __name__ == "__main__":
    unittest.main()
