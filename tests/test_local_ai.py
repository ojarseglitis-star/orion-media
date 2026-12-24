import io
import json
import socket
import tempfile
import threading
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

import local_ai
from local_ai import draft, draft_scenes, numbered

DIGEST = "a" * 64
BRIEF = {"topic": "Gravity batteries", "sources": ["https://example.org/reference"]}
MODEL = "example:local"

class DraftTest(unittest.TestCase):
    def transport(self, path, payload=None):
        if path == "/api/tags":
            return {"models": [{"name": MODEL, "digest": DIGEST, "size": 123}]}
        return {"done": True, "response": json.dumps({"title": "Gravity storage", "script": "A draft explanation."})}

    def test_valid(self):
        d = draft(BRIEF, MODEL, DIGEST, "license evidence", self.transport)
        self.assertFalse(d["publication_ready"])
        self.assertEqual(d["sources"], BRIEF["sources"])
        self.assertEqual(d["status"], "unverified_ai_proposal")

    def test_wrong_digest(self):
        with self.assertRaises(ValueError):
            draft(BRIEF, MODEL, "b" * 64, "license evidence", self.transport)

    def test_cloud_model(self):
        with self.assertRaises(ValueError):
            draft(BRIEF, "example:cloud", DIGEST, "license evidence", self.transport)

    def test_missing_license(self):
        with self.assertRaises(ValueError):
            draft(BRIEF, MODEL, DIGEST, "", self.transport)

    def test_unapproved_output_url(self):
        def fake(path, payload=None):
            if path == "/api/tags":
                return self.transport(path)
            return {"done": True, "response": '{"title":"x","script":"https://unapproved.example"}'}
        with self.assertRaises(ValueError):
            draft(BRIEF, MODEL, DIGEST, "license evidence", fake)

    def test_remote_inventory(self):
        def fake(path, payload=None):
            return {"models":[{"name":MODEL,"digest":DIGEST,"size":123,"remote_host":"example.org"}]}
        with self.assertRaises(ValueError):
            draft(BRIEF, MODEL, DIGEST, "license evidence", fake)

    def test_incomplete(self):
        def fake(path, payload=None):
            return self.transport(path) if path == "/api/tags" else {"done":False}
        with self.assertRaises(ValueError):
            draft(BRIEF, MODEL, DIGEST, "license evidence", fake)

    def test_invalid_source(self):
        with self.assertRaises(ValueError):
            draft({"topic":"x","sources":["file:///secret"]}, MODEL, DIGEST, "license evidence", self.transport)

    def test_broken_http_response_gives_clear_error(self):
        for reply in (b"NOT HTTP\r\n\r\n", b"HTTP/1.1 200 OK\r\nX: " + b"a" * 70_000 + b"\r\n\r\n"):
            with self.subTest(reply=reply[:15]), tempfile.TemporaryDirectory() as tmp, \
                    socket.create_server(("127.0.0.1", 0)) as server:
                def answer():
                    connection, _ = server.accept()
                    with connection:
                        connection.recv(65536)
                        connection.sendall(reply)

                thread = threading.Thread(target=answer, daemon=True)
                thread.start()
                brief, output, errors = Path(tmp) / "brief.json", Path(tmp) / "draft.json", io.StringIO()
                brief.write_text(json.dumps(BRIEF), encoding="utf-8")
                argv = ["local_ai.py", str(brief), str(output), "--model", MODEL, "--digest", DIGEST,
                        "--license-note", "evidence", "--confirm-offline"]
                with mock.patch.object(local_ai, "BASE", f"http://127.0.0.1:{server.getsockname()[1]}"), \
                        mock.patch("sys.argv", argv), redirect_stderr(errors), self.assertRaises(SystemExit) as stop:
                    local_ai.main()
                thread.join(5)
                self.assertEqual(stop.exception.code, 1)
                self.assertIn("No approved draft produced", errors.getvalue())
                self.assertFalse(output.exists())


TEXTS = {BRIEF["sources"][0]: "A lifted weight stores energy for later use. Pumps lift water to a high reservoir.\nThe plant delivers 20 megawatts."}


def scene_draft(text, evidence):
    scene = {"sentences": [{"text": text, "evidence": evidence}], "visual": "A tower", "shot": {"props": ["tank"]}}
    return {"title": "Lifting", "description": "Draft", "scenes": [scene] * 3}


class SceneDraftTest(unittest.TestCase):
    def run_model(self, *answers, check=None, **result):
        self.prompts = []

        def fake(path, payload=None, timeout=None):
            if path == "/api/tags":
                return {"models": [{"name": MODEL, "digest": DIGEST, "size": 123}]}
            self.prompts.append(payload["prompt"])
            return {"done": True, "response": json.dumps(answers[min(len(self.prompts), len(answers)) - 1]), **result}
        return draft_scenes(BRIEF, MODEL, DIGEST, "license evidence", TEXTS, {"type": "object"}, 24, check, fake)

    def test_evidence_numbers_become_exact_quotes(self):
        script, problems = self.run_model(scene_draft("Weights store energy.", [1, 99]))
        self.assertEqual(problems, [])
        self.assertEqual(script["status"], "unverified_ai_proposal")
        self.assertEqual([s["id"] for s in script["scenes"]], ["scene_01", "scene_02", "scene_03"])
        self.assertEqual(len(script["facts"]), 3)       # the invented source sentence 99 is dropped
        self.assertIn(script["facts"][0]["quote"], TEXTS[BRIEF["sources"][0]])

    def test_problems_go_back_to_the_model(self):
        def check(script):
            return ["no evidence for 90"] if "ninety" in script["scenes"][0]["sentences"][0] else []
        script, problems = self.run_model(scene_draft("It has ninety.", []), scene_draft("It works.", []), check=check)
        self.assertEqual((problems, len(self.prompts)), ([], 2))
        self.assertIn("no evidence for 90", self.prompts[1])
        self.assertEqual(self.run_model(scene_draft("It has ninety.", []), check=check)[1], ["no evidence for 90"])
        self.assertEqual(len(self.prompts), 3)

    def test_bad_answers(self):
        for answer, extra in ((scene_draft("See https://x.example", []), {}), ({"title": "x"}, {}), (scene_draft("Fine.", []), {"done_reason": "length"})):
            with self.subTest(answer), self.assertRaises(ValueError):
                self.run_model(answer, **extra)

    def test_excerpt_has_a_limit(self):
        lines = numbered({"https://a.example": "This sentence is about gravity and storage systems. " * 500}, "Gravity", 1000)
        self.assertLessEqual(sum(len(s) for _, s in lines), 1000)


if __name__ == "__main__":
    unittest.main()
