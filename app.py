"""Kotoba: a small Flask chat app with scripted (JSON) characters and SQLite history."""

import json
import os
import random
import re
import sqlite3
import uuid
from datetime import datetime, timezone

from flask import Flask, abort, g, jsonify, render_template, request, session

import retrieval
import textnorm

try:  # optional: loads GEMINI_API_KEY from a .env file next to app.py
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

try:
    from google import genai
    from google.genai import types
except ImportError:  # Gemini is optional; characters fall back to their JSON replies
    genai = types = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "chat.db")
CHAR_DIR = os.path.join(BASE_DIR, "characters")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.permanent_session_lifetime = 60 * 60 * 24 * 365  # keep history for a year

NAME_RE = re.compile(
    r"\b(?:my name is|call me|mening ismim|ismim)\s+([A-Za-z][A-Za-z'\-]{0,23})", re.I
)


# ---------- database ----------


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    TEXT NOT NULL,
                character  TEXT NOT NULL,
                sender     TEXT NOT NULL CHECK (sender IN ('user', 'bot')),
                text       TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_messages_thread
                ON messages (user_id, character, id);
            CREATE TABLE IF NOT EXISTS profiles (
                user_id TEXT PRIMARY KEY,
                name    TEXT
            );
            """)


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_message(uid, char_id, sender, text):
    created = now_iso()
    get_db().execute(
        "INSERT INTO messages (user_id, character, sender, text, created_at) VALUES (?, ?, ?, ?, ?)",
        (uid, char_id, sender, text, created),
    )
    get_db().commit()
    return created


# ---------- characters ----------


def load_characters():
    """Read characters/*.json on every call, so edits show up without a restart."""
    chars = {}
    for filename in sorted(os.listdir(CHAR_DIR)):
        if filename.endswith(".json"):
            char_id = filename[:-5]
            with open(os.path.join(CHAR_DIR, filename), encoding="utf-8") as f:
                data = json.load(f)
            data["id"] = char_id
            chars[char_id] = data
    return chars


def get_character(char_id):
    char = load_characters().get(char_id)
    if char is None:
        abort(404, description="Unknown character")
    return char


# ---------- reply engine ----------


def pick_reply(character, text, user_name, last_bot_text, use_fallback=True):
    lang = character.get("lang", "en")
    # patterns go through the same cleanup as the message, so "what's up" and "whats up" are one pattern
    rules = [
        (rule, [textnorm.normalize(p, lang) for p in rule["patterns"]])
        for rule in character["rules"]
    ]
    vocab = {w for _, patterns in rules for p in patterns for w in p.split()}
    norm = textnorm.fix_typos(textnorm.normalize(text, lang), vocab)

    best, best_score = [], 0
    for rule, patterns in rules:
        score = sum(
            len(p.split())
            for p in patterns
            if p and re.search(r"\b" + re.escape(p) + r"\b", norm)
        )
        if score > best_score:
            best, best_score = [rule], score
        elif score == best_score and score > 0:
            best.append(rule)

    if best:
        pool = random.choice(best)["replies"]
    elif use_fallback:
        pool = character["fallback"]
    else:
        return None
    options = [r for r in pool if r != last_bot_text] or pool
    name = user_name or character.get("default_name", "friend")
    return random.choice(options).replace("{user}", name)


# ---------- Gemini (optional, used by characters that have an "ai" block) ----------

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
_gemini_client = None


def get_gemini():
    """Return a Gemini client, or None if the SDK or GEMINI_API_KEY is missing."""
    global _gemini_client
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if genai is None or not api_key:
        return None
    if _gemini_client is None:
        _gemini_client = genai.Client(api_key=api_key)
    return _gemini_client


def gemini_reply(character, uid, char_id, user_name):
    """Ask Gemini for a reply in character. Returns None on any problem."""
    ai = character.get("ai")
    client = get_gemini()
    if not ai or client is None:
        return None

    rows = (
        get_db()
        .execute(
            "SELECT sender, text FROM messages WHERE user_id = ? AND character = ? ORDER BY id DESC LIMIT 12",
            (uid, char_id),
        )
        .fetchall()[::-1]
    )
    while (
        rows and rows[0]["sender"] == "bot"
    ):  # the conversation must start with the user
        rows = rows[1:]
    if not rows:
        return None

    contents = [
        types.Content(
            role="user" if r["sender"] == "user" else "model",
            parts=[types.Part(text=r["text"])],
        )
        for r in rows
    ]
    system = ai["system_instruction"]
    if user_name:
        system += f" The user's name is {user_name}."

    try:
        response = client.models.generate_content(
            model=os.environ.get("GEMINI_MODEL")
            or ai.get("model", DEFAULT_GEMINI_MODEL),
            contents=contents,
            config=types.GenerateContentConfig(system_instruction=system),
        )
        text = (response.text or "").strip()
    except Exception as exc:  # network, quota, bad key, safety block...
        app.logger.warning("Gemini request failed: %s", exc)
        return None
    return text[:1000] or None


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
    db = get_db()
    rows = db.execute(
        "SELECT sender, text, created_at FROM messages WHERE user_id = ? AND character = ? ORDER BY id",
        (uid, char_id),
    ).fetchall()
    if not rows:  # first visit (or just cleared): she greets you
        save_message(uid, char_id, "bot", char["greeting"])
        rows = db.execute(
            "SELECT sender, text, created_at FROM messages WHERE user_id = ? AND character = ? ORDER BY id",
            (uid, char_id),
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/chat/<char_id>")
def api_chat(char_id):
    char = get_character(char_id)
    uid = session["uid"]
    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()
    if not message or len(message) > 500:
        abort(400, description="Message must be 1 to 500 characters")

    db = get_db()
    save_message(uid, char_id, "user", message)

    profile = db.execute(
        "SELECT name FROM profiles WHERE user_id = ?", (uid,)
    ).fetchone()
    user_name = profile["name"] if profile else None

    match = NAME_RE.search(message)
    if match:
        user_name = match.group(1).capitalize()
        db.execute(
            "INSERT INTO profiles (user_id, name) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET name = excluded.name",
            (uid, user_name),
        )
        db.commit()

    last = db.execute(
        "SELECT text FROM messages WHERE user_id = ? AND character = ? AND sender = 'bot' "
        "ORDER BY id DESC LIMIT 1",
        (uid, char_id),
    ).fetchone()
    last_bot = last["text"] if last else None

    # Reply pipeline: Gemini (if configured) -> real-dialogue dataset -> scripted JSON rules.
    reply, source = gemini_reply(char, uid, char_id, user_name), "gemini"
    cfg = char.get("retrieval")
    dataset_first = bool(cfg) and cfg.get("mode", "first") == "first"

    def from_dataset():
        if (
            not cfg or match
        ):  # introductions ("my name is ...") keep the character's own voice
            return None
        return retrieval.best_reply(
            cfg["dataset"],
            message,
            cfg.get("min_score", 0.55),
            avoid=last_bot,
            lang=char.get("lang", "en"),
        )

    if reply is None and dataset_first and not match:
        # short messages ("hi", "ok", "thx", "how are you") are answered in the character's own voice when a rule knows them
        if len(message.split()) <= 4:
            reply, source = (
                pick_reply(char, message, user_name, last_bot, use_fallback=False),
                "json",
            )
    if reply is None and dataset_first:
        reply, source = from_dataset(), "dataset"
    if reply is None:
        source = "json"
        if match:
            reply = random.choice(char["name_replies"]).replace("{user}", user_name)
        else:
            reply = pick_reply(
                char,
                message,
                user_name,
                last_bot,
                use_fallback=not cfg or dataset_first,
            )
    if (
        reply is None
    ):  # mode "fallback": no rule matched, so try the dataset, then the fallback lines
        reply, source = from_dataset(), "dataset"
    if reply is None:
        reply, source = pick_reply(char, message, user_name, last_bot), "json"

    created = save_message(uid, char_id, "bot", reply)
    return jsonify(
        {"sender": "bot", "text": reply, "created_at": created, "source": source}
    )


@app.delete("/api/history/<char_id>")
def api_clear(char_id):
    get_character(char_id)
    get_db().execute(
        "DELETE FROM messages WHERE user_id = ? AND character = ?",
        (session["uid"], char_id),
    )
    get_db().commit()
    return "", 204


@app.errorhandler(400)
@app.errorhandler(404)
def json_error(err):
    return jsonify({"error": err.description}), err.code


init_db()

if __name__ == "__main__":
    app.run(debug=True)
