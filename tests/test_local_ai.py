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
from local_ai import draft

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

if __name__ == "__main__":
    unittest.main()
