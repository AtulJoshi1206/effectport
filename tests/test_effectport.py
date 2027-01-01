import unittest

from effectport import compare


class CompareTests(unittest.TestCase):
    def test_match(self):
        self.assertEqual(compare({"count": 1}, {"count": 1}).verdict, "match")

    def test_unintended_email(self):
        report = compare({"mail": 0}, {"mail": 1})
        self.assertEqual(report.verdict, "mismatch")
        self.assertEqual(report.changed, ("mail",))

    def test_extra_effect(self):
        report = compare({"count": 1}, {"count": 1, "payment": True})
        self.assertEqual(report.unexpected, ("payment",))
        self.assertEqual(report.verdict, "mismatch")

    def test_unknown(self):
        for observation in ({}, {"mail": None}):
            self.assertEqual(compare({"mail": 0}, observation).verdict, "unknown")

    def test_conflict_with_missing_evidence(self):
        report = compare({"mail": 0, "drafts": 1}, {"drafts": 2})
        self.assertEqual(report.verdict, "mismatch")
        self.assertEqual(report.unknown, ("mail",))

    def test_boolean_is_not_count(self):
        self.assertEqual(compare({"mail": 0}, {"mail": False}).verdict, "mismatch")

    def test_invalid_contracts(self):
        for contract in ({}, {"": 0}, {"mail": None}, {"cost": 1.5}):
            with self.assertRaises(ValueError):
                compare(contract, {})

    def test_extra_evidence(self):
        result = compare({"a": 1}, {"z": None, "mail.added": 0, "b": None})
        self.assertEqual(result.unknown, ("a", "b", "z"))
        self.assertEqual(result.verdict, "unknown")

    def test_zero_only_ignored_for_row_counts(self):
        result = compare({"a": 1}, {"a": 1, "fee": 0, "x.added": False, "y.removed": 0})
        self.assertEqual(result.unexpected, ("fee", "x.added"))

    def test_portable_action(self):
        from effectport import Action
        import json

        effects = {"invoice.added": 1}
        action = Action("save", effects)
        effects.clear()
        restored = Action(**json.loads(json.dumps(action.to_dict())))
        self.assertEqual(restored.check({"invoice.added": 1}).verdict, "match")
        with self.assertRaises(ValueError):
            Action(" ", {"a": 1})
