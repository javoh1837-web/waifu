# Kotoba

A small Flask chat app. Characters reply from scripted JSON dialogues, and every conversation is stored in SQLite.

## Run

    python -m venv .venv
    source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python app.py

Open http://127.0.0.1:5000

## Add a character

Drop a new file in `characters/`, for example `characters/mika.json`. The file name is the character id.
Copy an existing file and change these fields:

- `name`, `glyph` (one character shown in the avatar), `tagline`, `color`
- `greeting`: her first message
- `rules`: each rule has `patterns` (words or phrases to look for) and `replies` (one is picked at random)
- `fallback`: used when no rule matches
- `{user}` in any reply becomes the name the user gave with "my name is ..." (or `default_name`)

Characters reload on every request, so you do not need to restart the server.

## How replies are picked

`pick_reply()` in `app.py` scores each rule by how many of its patterns appear in the message (longer phrases score more),
then picks a random reply from the best rule and avoids repeating her last message.

## Database

`chat.db` is created on first run. Tables: `messages` (history per visitor and character) and `profiles` (the name each visitor gave).
Each browser gets an anonymous id in a signed cookie. Set `SECRET_KEY` in your environment before deploying.
