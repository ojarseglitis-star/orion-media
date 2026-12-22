"""Local owner-only Telegram controller. No publishing functionality."""
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from urllib.request import Request, urlopen

BOT = "orionmediacontrol_bot"
ROOT = Path(__file__).resolve().parent
LIMIT = 49_000_000
TTL = 900


class BotError(Exception):
    pass


class API:
    def __init__(self, token):
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise BotError("Invalid token format.")
        self._base = "https://api.telegram.org/bot" + token + "/"

    def call(self, method, fields, video=None):
        if video is None:
            data = json.dumps(fields).encode()
            headers = {"Content-Type": "application/json"}
        else:
            boundary = secrets.token_hex(24)
            chunks = []
            for key, value in fields.items():
                chunks.append(("--" + boundary + "\r\nContent-Disposition: form-data; name=\"" + key + "\"\r\n\r\n" + str(value) + "\r\n").encode())
            chunks += [("--" + boundary + "\r\nContent-Disposition: form-data; name=\"video\"; filename=\"video.mp4\"\r\nContent-Type: video/mp4\r\n\r\n").encode(), video, ("\r\n--" + boundary + "--\r\n").encode()]
            data = b"".join(chunks)
            headers = {"Content-Type": "multipart/form-data; boundary=" + boundary}
        try:
            with urlopen(Request(self._base + method, data=data, headers=headers), timeout=90) as response:
                result = json.loads(response.read(2 * 1024 * 1024))
            if not isinstance(result, dict) or result.get("ok") is not True:
                raise BotError("Telegram API rejected the request.")
            return result["result"]
        except Exception:
            # Never include an HTTP exception, URL or token in user-visible errors.
            raise BotError("Telegram request failed. Check connection, token and competing bot processes.") from None

    def send(self, owner, text):
        return self.call("sendMessage", {"chat_id": owner, "text": text})


def private_message(update):
    msg = update.get("message", {})
    chat, sender = msg.get("chat", {}), msg.get("from", {})
    uid = sender.get("id")
    if chat.get("type") != "private" or type(uid) is not int or uid <= 0 or chat.get("id") != uid or sender.get("is_bot") is not False:
        return None
    text = msg.get("text")
    return (uid, text.strip()) if isinstance(text, str) else None


def load_preview(directory):
    directory = Path(directory)
    with (directory / "render.json").open("rb") as f:
        manifest = json.loads(f.read(256 * 1024))
    if not isinstance(manifest, dict) or manifest.get("publication_ready") is not False or manifest.get("status") not in ("silent_preview", "narrated_draft"):
        raise ValueError("Invalid draft manifest")
    with (directory / "video.mp4").open("rb") as f:
        video = f.read(LIMIT + 1)
    if not video or len(video) > LIMIT:
        raise ValueError("Missing or oversized video")
    digest = hashlib.sha256(video).hexdigest()
    if digest != manifest.get("video_sha256"):
        raise ValueError("Video hash mismatch")
    return video, digest, manifest["status"]


def save_decision(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
            name = f.name
            json.dump(record, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


class Controller:
    def __init__(self, api, owner, directory, receipt):
        self.api, self.owner = api, owner
        self.directory, self.receipt = Path(directory), Path(receipt)
        self.pending = None

    def handle(self, update):
        pair = private_message(update)
        if pair is None or pair[0] != self.owner:
            return
        text = pair[1]
        parts = text.split()
        command = parts[0] if parts else ""
        if command in ("/start", "/help"):
            self.api.send(self.owner, "ORION MEDIA: /status, /preview. Pēc video saņemšanas izmanto norādīto /approve vai /reject komandu. Publicēšana nav pieslēgta.")
        elif command == "/status":
            try:
                _, digest, status = load_preview(self.directory)
                self.api.send(self.owner, "Media Engine: melnraksts gatavs (" + status + "). SHA-256: " + digest[:12] + ". Izmanto /preview.")
            except (OSError, ValueError, TypeError):
                self.api.send(self.owner, "Media Engine: pārbaudāms MP4 vēl nav gatavs. Vispirms izpildi render_preview.cmd.")
        elif command == "/preview":
            self.pending = None
            try:
                video, digest, status = load_preview(self.directory)
            except (OSError, ValueError, TypeError):
                self.api.send(self.owner, "Nav derīga video melnraksta. Pārbaudi render.json un video.mp4.")
                return
            nonce = secrets.token_hex(8)
            caption = ("ORION MEDIA — " + status + "\nTikai iekšējai pārbaudei. Nav gatavs publicēšanai.\n"
                       + "/approve " + nonce + "\n/reject " + nonce + "\nDerīgs 15 minūtes.")
            self.api.call("sendVideo", {"chat_id": self.owner, "caption": caption, "supports_streaming": "true"}, video)
            self.pending = (nonce, digest, time.monotonic() + TTL)
        elif command in ("/approve", "/reject"):
            pending = self.pending
            if len(parts) != 2 or pending is None or time.monotonic() > pending[2] or not secrets.compare_digest(parts[1].encode(), pending[0].encode()):
                self.api.send(self.owner, "Nederīgs vai beidzies apstiprinājums. Izmanto /preview.")
                return
            self.pending = None
            try:
                _, digest, status = load_preview(self.directory)
                if digest != pending[1]:
                    raise ValueError("Draft changed")
                save_decision(self.receipt, {"video_sha256": digest, "status": status, "decision": "approved_draft" if command == "/approve" else "rejected_draft", "publication_ready": False, "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            except (OSError, ValueError, TypeError):
                self.api.send(self.owner, "Video mainījies vai lēmumu nevar saglabāt. Izmanto /preview vēlreiz.")
                return
            self.api.send(self.owner, "Lēmums saglabāts lokāli. Nekas nav publicēts.")
        else:
            self.api.send(self.owner, "Izmanto /help.")


def run():
    token = os.environ.get("ORION_MEDIA_TELEGRAM_TOKEN") or getpass.getpass("ORION MEDIA bot token (hidden): ")
    api = API(token.strip())
    identity = api.call("getMe", {})
    if identity.get("username", "").lower() != BOT:
        raise BotError("Wrong bot. Use only @OrionMediaControl_bot.")
    challenge = "/pair " + secrets.token_hex(12)
    print("Atver https://t.me/OrionMediaControl_bot un nosūti tieši šo vienreizējo komandu:")
    print(challenge, flush=True)
    offset, owner, deadline = 0, None, time.monotonic() + 180
    while owner is None and time.monotonic() < deadline:
        updates = api.call("getUpdates", {"offset": offset, "timeout": 10, "allowed_updates": ["message"]})
        for update in updates:
            offset = max(offset, update["update_id"] + 1)
            pair = private_message(update)
            # A long poll can return after the deadline, so check it again here.
            if owner is None and time.monotonic() < deadline and pair and secrets.compare_digest(pair[1].encode(), challenge.encode()):
                owner = pair[0]
    if owner is None:
        raise BotError("Pairing expired. Restart and try again.")
    # All messages in the pairing batch are acknowledged; only subsequent commands run.
    controller = Controller(api, owner, ROOT / "output", Path.home() / ".orion-media" / "decision.json")
    api.send(owner, "ORION MEDIA savienots. /status, /preview, /help")
    print("Savienots. Ctrl+C aptur botu. Atstāj šo logu atvērtu.", flush=True)
    while True:
        updates = api.call("getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": ["message"]})
        for update in updates:
            offset = max(offset, update["update_id"] + 1)
            controller.handle(update)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("\nBots apturēts.")
    except BotError as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        sys.exit(1)
    except Exception:
        print("ERROR: local configuration or Telegram response invalid.", file=sys.stderr)
        sys.exit(1)
