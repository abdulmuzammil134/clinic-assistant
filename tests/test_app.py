import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import assistant  # noqa: E402
from app import create_app  # noqa: E402


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.bot = assistant.Assistant(use_claude=False)

    def test_finds_the_right_section(self):
        cases = {
            "what time do you open on sunday": "Opening hours",
            "how much is a root canal for a molar": "Root canal treatment",
            "do you take credit cards or upi": "Payment and insurance",
            "is there parking": "Location and parking",
            "can my 5 year old come": "Children",
            "do you take insurance?": "Payment and insurance",
            "I'd like to book a cleaning this week": "Teeth cleaning",
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertEqual(self.bot.reply(question)["sources"], [expected])

    def test_unknown_question_hands_off(self):
        reply = self.bot.reply("do you sell pizza")
        self.assertFalse(reply["confident"])
        self.assertTrue(reply["wants_booking"])

    def test_emergency_words_skip_the_model(self):
        bot = assistant.Assistant(use_claude=True)
        with mock.patch.object(assistant, "ask_claude") as ask:
            reply = bot.reply("my face is swollen and it hurts")
        ask.assert_not_called()
        self.assertIn("call the clinic", reply["answer"])

    def test_booking_intent(self):
        self.assertTrue(self.bot.reply("I want to book an appointment for cleaning")["wants_booking"])

    def test_claude_answer_is_used_when_enabled(self):
        bot = assistant.Assistant(use_claude=True)
        fake = {"answer": "We open at 9:30.", "confident": True, "wants_booking": False}
        with mock.patch.object(assistant, "ask_claude", return_value=fake) as ask:
            reply = bot.reply("when do you open")
        self.assertEqual(reply["answer"], "We open at 9:30.")
        sent_sections = ask.call_args.args[1]
        self.assertEqual(sent_sections[0].title, "Opening hours")

    def test_falls_back_when_claude_fails(self):
        bot = assistant.Assistant(use_claude=True)
        with mock.patch.object(assistant, "ask_claude", side_effect=RuntimeError("no network")):
            reply = bot.reply("when do you open")
        self.assertEqual(reply["sources"], ["Opening hours"])


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["ADMIN_PASSWORD"] = "test-pass"
        app = create_app(db_path=os.path.join(self.tmp.name, "t.db"),
                         assistant=assistant.Assistant(use_claude=False))
        self.client = app.test_client()
        token = base64.b64encode(b"admin:test-pass").decode()
        self.auth = {"Authorization": f"Basic {token}"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_chat(self):
        res = self.client.post("/api/chat", json={"message": "teeth whitening price"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("8,000", res.get_json()["answer"])

    def test_empty_chat_rejected(self):
        self.assertEqual(self.client.post("/api/chat", json={"message": "  "}).status_code, 400)

    def test_lead_validation(self):
        res = self.client.post("/api/lead", json={"name": "Ravi", "phone": "123"})
        self.assertEqual(res.status_code, 400)

    def test_lead_saved_and_exported(self):
        res = self.client.post("/api/lead", json={
            "name": "Ravi Kumar", "phone": "98480 12345", "preferred_time": "Sat morning",
            "question": "cleaning cost"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.client.get("/admin").status_code, 401)
        page = self.client.get("/admin", headers=self.auth).get_data(as_text=True)
        self.assertIn("Ravi Kumar", page)
        csv_text = self.client.get("/admin/leads.csv", headers=self.auth).get_data(as_text=True)
        self.assertIn("9848012345", csv_text)

    def test_status_update(self):
        self.client.post("/api/lead", json={"name": "Asha", "phone": "9000000001"})
        res = self.client.post("/admin/leads/1/status", data={"status": "booked"}, headers=self.auth)
        self.assertEqual(res.status_code, 302)
        self.assertIn("selected>booked", self.client.get("/admin", headers=self.auth).get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
