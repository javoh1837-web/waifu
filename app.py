"""Kotoba: a small Flask chat app with scripted (JSON) characters and SQLAlchemy history."""

import json
import os
import random
import re
import uuid
from datetime import datetime, timezone

from flask import Flask, abort, jsonify, render_template, request, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, Index, delete, select

from matcher import best_rules

try:  # optional: loads SECRET_KEY from a .env file next to app.py
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "chat.db")
CHAR_DIR = os.path.join(BASE_DIR, "characters")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.permanent_session_lifetime = 60 * 60 * 24 * 365  # keep history for a year

# Absolute path keeps using the same chat.db next to app.py (not instance/).
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", f"sqlite:///{DB_PATH}"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

NAME_RE = re.compile(
    r"\b(?:my name is|call me|mening ismim|ismim)\s+([A-Za-z][A-Za-z'\-]{0,23})", re.I
)


# ---------- models ----------


class Message(db.Model):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("sender IN ('user', 'bot')", name="ck_messages_sender"),
        Index("idx_messages_thread", "user_id", "character", "id"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Text, nullable=False)
    character = db.Column(db.Text, nullable=False)
    sender = db.Column(db.Text, nullable=False)
    text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.Text, nullable=False)

    def to_dict(self):
        return {
            "sender": self.sender,
            "text": self.text,
            "created_at": self.created_at,
        }


class Profile(db.Model):
    __tablename__ = "profiles"

    user_id = db.Column(db.Text, primary_key=True)
    name = db.Column(db.Text)


class Unmatched(db.Model):
    """Messages no rule matched well enough; review them with review.py."""

    __tablename__ = "unmatched"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    character = db.Column(db.Text, nullable=False)
    text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.Text, nullable=False)


with app.app_context():
    db.create_all()  # creates missing tables; existing chat.db data is kept


# ---------- database helpers ----------


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def thread_query(uid, char_id):
    return select(Message).where(Message.user_id == uid, Message.character == char_id)


def save_message(uid, char_id, sender, text):
    created = now_iso()
    db.session.add(
        Message(
            user_id=uid,
            character=char_id,
            sender=sender,
            text=text,
            created_at=created,
        )
    )
    db.session.commit()
    return created


# ---------- characters ----------


def load_characters():
    """Read characters/*.json on every call, so edits show up without a restart."""
    chars = {}
    for filename in sorted(os.listdir(CHAR_DIR)):
        if filename.endswith(".json"):
            char_id = filename[:-5]
            path = os.path.join(CHAR_DIR, filename)
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            data["id"] = char_id
            data["_mtime"] = os.path.getmtime(path)
            chars[char_id] = data
    return chars


def get_character(char_id):
    char = load_characters().get(char_id)
    if char is None:
        abort(404, description="Unknown character")
    return char


# ---------- reply engine ----------


def normalize(text):
    return re.sub(r"[^\w\s']", " ", text.lower())


def pick_reply(character, text, user_name, last_bot_text):
    hits = best_rules(character, normalize(text))  # scikit-learn similarity match
    if hits:
        pool = character["rules"][random.choice(hits)]["replies"]
    else:
        pool = character["fallback"]
    options = [r for r in pool if r != last_bot_text] or pool
    name = user_name or character.get("default_name", "friend")
    reply = random.choice(options).replace("{user}", name)
    return reply, bool(hits)


# ---------- routes ----------


@app.before_request
def ensure_user():
    if "uid" not in session:
        session["uid"] = uuid.uuid4().hex
        session.permanent = True


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/characters")
def api_characters():
    keys = ("id", "name", "glyph", "tagline", "color")
    return jsonify([{k: c[k] for k in keys} for c in load_characters().values()])


@app.get("/api/history/<char_id>")
def api_history(char_id):
    char = get_character(char_id)
    uid = session["uid"]
    query = thread_query(uid, char_id).order_by(Message.id)
    rows = db.session.scalars(query).all()
    if not rows:  # first visit (or just cleared): she greets you
        save_message(uid, char_id, "bot", char["greeting"])
        rows = db.session.scalars(query).all()
    return jsonify([m.to_dict() for m in rows])


@app.post("/api/chat/<char_id>")
def api_chat(char_id):
    char = get_character(char_id)
    uid = session["uid"]
    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()
    if not message or len(message) > 500:
        abort(400, description="Message must be 1 to 500 characters")

    save_message(uid, char_id, "user", message)

    profile = db.session.get(Profile, uid)
    user_name = profile.name if profile else None

    match = NAME_RE.search(message)
    if match:
        user_name = match.group(1).capitalize()
        if profile:
            profile.name = user_name
        else:
            db.session.add(Profile(user_id=uid, name=user_name))
        db.session.commit()

    if match:
        reply = random.choice(char["name_replies"]).replace("{user}", user_name)
    else:
        last_bot_text = db.session.scalar(
            select(Message.text)
            .where(
                Message.user_id == uid,
                Message.character == char_id,
                Message.sender == "bot",
            )
            .order_by(Message.id.desc())
            .limit(1)
        )
        reply, matched = pick_reply(char, message, user_name, last_bot_text)
        if not matched:  # remember it so we can teach her later (see review.py)
            db.session.add(
                Unmatched(character=char_id, text=message, created_at=now_iso())
            )
            db.session.commit()

    created = save_message(uid, char_id, "bot", reply)
    return jsonify({"sender": "bot", "text": reply, "created_at": created})


@app.delete("/api/history/<char_id>")
def api_clear(char_id):
    get_character(char_id)
    db.session.execute(
        delete(Message).where(
            Message.user_id == session["uid"], Message.character == char_id
        )
    )
    db.session.commit()
    return "", 204


@app.errorhandler(400)
@app.errorhandler(404)
def json_error(err):
    return jsonify({"error": err.description}), err.code


if __name__ == "__main__":
    app.run(debug=True)
