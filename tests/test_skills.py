import unittest
from effectport.skills import learn


class Learning(unittest.TestCase):
    def test_preservation(self):
        workflow = {"steps": [{"action": "click", "intent": "Trash draft"}]}
        before = dict(id=1, status="draft", currency="USD", amount=10,
                      items=1, number="123", deleted=None)
        after = dict(before, deleted="today")
        skill = learn(workflow, before, after, mail_count=0)
        self.assertNotIn("123", str(skill.to_dict()))
        for bad in ({}, dict(after, amount=0), dict(after, items=0)):
            with self.assertRaises(ValueError):
                learn(workflow, before, bad, mail_count=0)


class Transfer(unittest.TestCase):
    def test_trial(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        import runpy
        lab = runpy.run_path(str(Path(__file__).resolve().parents[1] / "lab.py"))
        setup, mark, skill, REFERENCE = (lab[k] for k in ("setup", "mark", "skill", "REFERENCE"))
        from effectport.transfer import adapt

        def rank(query, choices):
            targets = {"invoices":"bills", "invoice items":"bill_items",
                       "invoice status":"state", "invoice number":"bill_number",
                       "currency":"currency", "total amount":"amount_due",
                       "deleted at":"deleted_at"}
            return sorted(choices, key=lambda col: col != targets[query])

        with TemporaryDirectory() as work:
            db = Path(work) / "db"
            out = Path(work) / "result"
            setup(db)
            original = db.read_bytes()
            args = dict(reference=REFERENCE, count=lambda: 0, output=out,
                        restore=lambda d,i: mark(d,i,None))
            with self.assertRaises(ValueError):
                adapt(skill(), db, rank, trial=lambda d,i: None, **args)
            self.assertFalse(out.exists())
            with self.assertRaises(ValueError):
                adapt(skill(), db, rank, trial=mark, limit=1, **args)
            self.assertFalse(out.exists())
            from effectport.transfer import MissingMail
            with self.assertRaises(MissingMail):
                adapt(skill(), db, rank, trial=mark, **dict(args, count=None))
            self.assertFalse(out.exists())
            self.assertEqual(adapt(skill(), db, rank, trial=mark, **args), 2)
            self.assertEqual(json.loads(out.read_text())["units"], "cents")
            self.assertEqual(db.read_bytes(), original)


class AssignmentTests(unittest.TestCase):
    def test_complete_rankings_match_exhaustive_search(self):
        from effectport.transfer import _assignments
        from itertools import permutations
        options = ["abcde", "abcde", "bcdae", "cabde"]
        rows = list(permutations(options[0], len(options)))
        def score(row):
            return sum(order.index(name) for order, name in zip(options, row)), row
        self.assertEqual(_assignments(options, 9), sorted(rows, key=score)[:9])
        self.assertEqual(_assignments(["abc", "abc", "abc", "abc"], 1), [])
