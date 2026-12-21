import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import traceback
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import telegram_control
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


    def test_failed_preview_leaves_nothing_to_approve(self):
        self.bot.handle(update(100, "/preview"))
        old = self.bot.pending[0]
        with patch.object(self.api, "call", side_effect=BotError("offline")):
            with self.assertRaises(BotError):
                self.bot.handle(update(100, "/preview"))
        self.assertIsNone(self.bot.pending)
        self.bot.handle(update(100, "/approve " + old))
        self.assertFalse(self.receipt.exists())

    def test_failed_confirmation_does_not_reopen_decision(self):
        self.bot.handle(update(100, "/preview"))
        nonce = self.bot.pending[0]
        with patch.object(self.api, "send", side_effect=BotError("offline")):
            with self.assertRaises(BotError):
                self.bot.handle(update(100, "/reject " + nonce))
        self.bot.handle(update(100, "/approve " + nonce))
        self.assertEqual(json.loads(self.receipt.read_text())["decision"], "rejected_draft")


class NetworkFailureTest(unittest.TestCase):
    """urlopen is replaced; no request leaves the process."""

    def test_errors_never_expose_token(self):
        token = "123:SYNTHETIC-not-a-real-token"
        url = "https://api.telegram.org/bot" + token + "/getMe"
        failures = {"unauthorized": HTTPError(url, 401, "Unauthorized " + url, {}, None),
                    "dns": URLError("cannot resolve " + url), "timeout": TimeoutError(url)}
        replies = {"rejected": b'{"ok": false, "description": "bad"}', "not json": b"<html>", "list": b"[]"}
        cases = {**{k: {"side_effect": v} for k, v in failures.items()},
                 **{k: {"return_value": io.BytesIO(v)} for k, v in replies.items()}}
        for name, behaviour in cases.items():
            with self.subTest(name), patch("telegram_control.urlopen", **behaviour):
                with self.assertRaises(BotError) as caught:
                    API(token).call("getMe", {})
                self.assertNotIn(token, "".join(traceback.format_exception(caught.exception)))


class PairingTest(unittest.TestCase):
    """run() against a scripted API and clock: synthetic token, no network, no sleeping."""

    def pair(self, senders, seconds_per_poll=1, username=telegram_control.BOT):
        test, out = self, io.StringIO()
        self.sent, self.polls, now = [], 0, [0.0]

        class ScriptedAPI:
            def __init__(self, token):
                pass

            def call(self, method, fields, video=None):
                if method == "getMe":
                    return {"username": username}
                test.assertEqual(method, "getUpdates")
                test.polls += 1
                now[0] += seconds_per_poll
                if test.polls > len(senders):
                    raise BotError("network down")
                uid, text = senders[test.polls - 1]
                challenge = next(line for line in out.getvalue().splitlines() if line.startswith("/pair "))
                return [{"update_id": test.polls, **update(uid, text.replace("CODE", challenge))}]

            def send(self, owner, text):
                test.sent.append(owner)

        with patch("telegram_control.API", ScriptedAPI), patch("telegram_control.time.monotonic", lambda: now[0]), \
                patch.dict("os.environ", {"ORION_MEDIA_TELEGRAM_TOKEN": "123:synthetic"}), contextlib.redirect_stdout(out):
            with self.assertRaises(BotError) as caught:
                telegram_control.run()
        return str(caught.exception)

    def test_only_exact_code_pairs_and_stranger_is_ignored(self):
        error = self.pair([(200, "/pair wrong"), (100, "CODE"), (200, "CODE"), (200, "/help")])
        self.assertEqual(error, "network down")
        self.assertEqual(self.sent, [100])

    def test_no_code_before_deadline(self):
        self.assertIn("Pairing expired", self.pair([(100, "/start")] * 5, seconds_per_poll=60))
        self.assertEqual(self.sent, [])

    def test_code_arriving_after_deadline_rejected(self):
        self.assertIn("Pairing expired", self.pair([(100, "CODE")], seconds_per_poll=181))
        self.assertEqual(self.sent, [])

    def test_wrong_bot_stops_before_polling(self):
        self.assertIn("Wrong bot", self.pair([], username="another_bot"))
        self.assertEqual(self.polls, 0)


if __name__ == "__main__":
    unittest.main()
