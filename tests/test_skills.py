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
