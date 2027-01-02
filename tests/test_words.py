import unittest
from effectport.automatic import _choose, _mapping
from effectport.screen import StepError


class Words(unittest.TestCase):
    def test_no_named_answer(self):
        with self.assertRaises(StepError):
            _choose("Teams", ["Groups"])
        with self.assertRaises(StepError):
            _mapping((("groups", ("id","name")), ("projects", ("id","name"))), ("teams.name",))

    def test_unique_shape(self):
        self.assertEqual(_mapping((("people",("id","name","email")), ("departments",("id","name"))),
                                  ("units.name",)), ("departments",("name",)))

