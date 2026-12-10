import json
import unittest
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

if __name__ == "__main__":
    unittest.main()
