import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from telegram_control import Controller, private_message, load_preview, API, BotError


def update(uid, text, chat_type="private"):
    return {"message": {"chat": {"id": uid, "type": chat_type}, "from": {"id": uid, "is_bot": False}, "text": text}}


class FakeAPI:
    def __init__(self):
        self.events = []
    def send(self, owner, text):
        self.events.append(("message", owner, text))
    def call(self, method, fields, video=None):
        self.events.append((method, fields, video))


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.api = FakeAPI()
        self.receipt = self.root / "receipt.json"
        self.bot = Controller(self.api, 100, self.root, self.receipt)
        self.draft(b"test bytes")

    def draft(self, video):
        (self.root / "video.mp4").write_bytes(video)
        (self.root / "render.json").write_text(json.dumps({"video_sha256": hashlib.sha256(video).hexdigest(), "status": "silent_preview", "publication_ready": False}))

    def test_owner_only(self):
        self.bot.handle(update(200, "/preview"))
        self.bot.handle(update(100, "/preview", "group"))
        self.assertEqual(self.api.events, [])

    def test_chat_sender_mismatch(self):
        u = update(100, "/preview")
        u["message"]["chat"]["id"] = 200
        self.assertIsNone(private_message(u))

    def test_preview_and_approval_replay(self):
        self.bot.handle(update(100, "/preview"))
        self.assertEqual(self.api.events[-1][0], "sendVideo")
        nonce = self.bot.pending[0]
        self.bot.handle(update(100, "/approve " + nonce))
        result = json.loads(self.receipt.read_text())
        self.assertEqual(result["decision"], "approved_draft")
        self.assertFalse(result["publication_ready"])
        self.bot.handle(update(100, "/reject " + nonce))
        self.assertEqual(result, json.loads(self.receipt.read_text()))

    def test_reject(self):
        self.bot.handle(update(100, "/preview"))
        self.bot.handle(update(100, "/reject " + self.bot.pending[0]))
        self.assertEqual(json.loads(self.receipt.read_text())["decision"], "rejected_draft")

    def test_changed_draft(self):
        self.bot.handle(update(100, "/preview"))
        nonce = self.bot.pending[0]
        self.draft(b"changed")
        self.bot.handle(update(100, "/approve " + nonce))
        self.assertFalse(self.receipt.exists())

    def test_corrupted_video(self):
        (self.root / "video.mp4").write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            load_preview(self.root)
        self.bot.handle(update(100, "/preview"))
        self.assertIsNone(self.bot.pending)

    def test_expired_and_unicode_nonce(self):
        self.bot.handle(update(100, "/preview"))
        self.bot.handle(update(100, "/approve ā"))
        self.assertFalse(self.receipt.exists())
        with patch("telegram_control.time.monotonic", return_value=self.bot.pending[2] + 1):
            self.bot.handle(update(100, "/approve " + self.bot.pending[0]))
        self.assertFalse(self.receipt.exists())

    def test_unready_manifest(self):
        (self.root / "render.json").write_text('{"publication_ready":true}')
        with self.assertRaises(ValueError):
            load_preview(self.root)

    def test_status(self):
        self.bot.handle(update(100, "/status"))
        self.assertIn("silent_preview", self.api.events[-1][2])

    def test_invalid_token(self):
        with self.assertRaises(BotError):
            API("invalid")


if __name__ == "__main__":
    unittest.main()
