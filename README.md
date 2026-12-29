# Kotoba

A small Flask chat app. Characters reply from scripted JSON dialogues, and every conversation is stored in SQLite.

## Run

    python -m venv .venv
    source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python app.py

Open http://127.0.0.1:5000

## Add a character

Drop a new file in `characters/`, for example `characters/mika.json`. Characters can use any language (see `nilufar.json`, in Uzbek). Name introductions are recognized for "my name is", "call me", "mening ismim" and "ismim"; add more in `NAME_RE` in `app.py`. The file name is the character id.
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

## Gemini replies (Hana)

Hana can answer with the Gemini API. Characters with an `"ai"` block in their JSON use it; all others use scripted replies.

1. Create a key at https://aistudio.google.com/apikey
2. Copy `.env.example` to `.env` and paste the key after `GEMINI_API_KEY=`
3. Restart `python app.py`

If the key is missing or a request fails, Hana falls back to her JSON replies, so the app never breaks.
Keep `.env` out of Git (it is already in `.gitignore`). To change her personality, edit `ai.system_instruction` in `characters/hana.json`.
To give another character Gemini, copy the `"ai"` block into their file.

## Real dialogue dataset (retrieval)

Hana, Yuki and Tsukiko can answer with lines from a real dialogue dataset, with no AI involved.
`retrieval.py` compares the message with every prompt in `data/english.csv` (TF-IDF + cosine similarity) and replies with the
response of the closest one. It only answers when the match is good: similarity at or above `min_score`, and the two sentences
must share their real content words (so "i love you" no longer matches "i love baseball"). Otherwise the scripted JSON rules answer.

Reply order for a character: Gemini (only if a key is set and the character has an `ai` block) -> dataset -> JSON rules -> fallback lines.
Remove the `ai` block from a character to turn Gemini off for them.

Configure it per character in its JSON file:

    "retrieval": {"dataset": "english", "min_score": 0.55, "mode": "first"}

- `dataset`: file name in `data/` without `.csv`
- `min_score`: raise it (0.7) for fewer but safer dataset replies, lower it (0.45) for more
- `mode`: `first` tries the dataset before the JSON rules; `fallback` uses the JSON rules first and the dataset only when no rule matches,
  which keeps the character more in voice

Use your own data: create `data/mydata.csv` with the columns `prompt,response` (UTF-8) and point `dataset` at it.
`python scripts/build_dataset.py russian` builds other languages from the same corpus (there is none for Uzbek).
The file is re-read automatically when it changes. Nilufar has no `retrieval` block, because the dataset is English.

## Messy messages

`textnorm.py` cleans every message (and every rule pattern) before matching, so these all work:

- case and punctuation: `HELLO!!`, `Hey...`
- slang and short words: `hru`, `wyd`, `sup`, `thx`, `ty`, `gm`, `gn`, `idk`, `k`, `u`, `ur`, `luv`, `im`, `dont`
- stretched words and laughs: `heyyyy`, `okayyy`, `hahahaha`
- typos: `helo`, `thnaks` (a word is only corrected when a close match exists in the rules or dataset)
- Uzbek apostrophes: `ko'raman`, `ko‘raman` and `koraman` are the same word

Add your own shorthand in the `SLANG` table in `textnorm.py`. A character's `"lang"` (`"en"` by default, `"uz"` for Nilufar) picks the table.
In `"first"` mode, a short message (4 words or fewer) that one of the character's rules understands is answered by that rule,
so "hi", "ok" and "thx" stay in her voice. Longer or unknown messages go to the dataset.
