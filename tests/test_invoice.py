import unittest
from effectport import invoice_goal


class Invoices(unittest.TestCase):
    def test_rounding(self):
        rows = [(1,"0.005"), (1,"0.005")]
        goal = invoice_goal(rows, "USD")
        actual = {"currency":"USD", "amount":1, "item.added":2}
        self.assertEqual(goal.check(actual).changed, ("amount",))
        self.assertEqual(invoice_goal(rows, "USD", rounding="invoice").check(actual).verdict, "match")
        self.assertEqual(invoice_goal([(2,"2.75")], "JPY", digits=0).expected["amount"], 6)
        self.assertEqual(invoice_goal([(3,"1.005")], "KWD", digits=3).expected["amount"], 3015)

    def test_bad_data(self):
        for rows in ([], [(0,"1")], [(1,0.1)], [(1,"NaN")], [(1,"1e90")]):
            with self.assertRaises(ValueError):
                invoice_goal(rows,"USD")
