import smtplib
import unittest

from effectport.mailbox import Mailbox


class MailboxTests(unittest.TestCase):
    def send(self, mail, subject="Hello", body="Hi\r\n.dot\r\n"):
        with smtplib.SMTP(mail.host, mail.port, timeout=5) as client:
            client.sendmail("a@example.test", ["b@example.test", "c@example.test"], f"Subject: {subject}\r\n\r\n{body}")

    def test_count_is_unknown_until_proven(self):
        with Mailbox() as mail:
            self.send(mail)
            self.assertIsNone(mail())
            self.assertTrue(mail.prove(lambda: self.send(mail, "Check")))
            self.assertEqual(mail(), 2)
            self.assertEqual(mail.messages[-1], {
                "from": "a@example.test", "to": ["b@example.test", "c@example.test"], "subject": "Check"})

    def test_an_app_that_cannot_send_proves_nothing(self):
        def refused():
            raise RuntimeError("not set up")
        with Mailbox() as mail:
            self.assertFalse(mail.prove(refused))
            self.assertEqual(mail.problem, "not set up")
            self.assertFalse(mail.prove(lambda: None, wait=0.05))
            self.assertIsNone(mail())

    def test_sign_in_is_accepted_and_not_kept(self):
        with Mailbox() as mail, smtplib.SMTP(mail.host, mail.port, timeout=5) as client:
            client.login("someone", "synthetic-password")
            client.sendmail("a@example.test", "b@example.test", "Subject: x\r\n\r\nx")
            self.assertEqual(len(mail.messages), 1)
            self.assertNotIn("synthetic-password", str(vars(mail)))


if __name__ == "__main__":
    unittest.main()
