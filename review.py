"""Teach your characters from the messages they didn't understand.

python review.py                       # review unmatched messages one by one
python review.py test hana "im so tired"   # which rule would answer this?
"""

import json
import os
import re
import sqlite3
import sys
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "chat.db")
CHAR_DIR = os.path.join(BASE_DIR, "characters")


def clean(text):
    """Same normalisation the app uses, plus collapsed spaces."""
    text = re.sub(r"[^\w\s']", " ", text.lower())
    return " ".join(text.split())


def char_path(char_id):
    return os.path.join(CHAR_DIR, f"{char_id}.json")


def load_char(char_id):
    with open(char_path(char_id), encoding="utf-8") as f:
        data = json.load(f)
    data["id"] = char_id
    return data


def save_char(char_id, data):
    data = {k: v for k, v in data.items() if k not in ("id", "_mtime")}
    with open(char_path(char_id), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def fetch_unmatched():
    """Group identical messages: {(character, text): {"ids": [...], "count": n}}."""
    try:
        with sqlite3.connect(DB_PATH) as db:
            rows = db.execute(
                "SELECT id, character, text FROM unmatched ORDER BY id"
            ).fetchall()
    except sqlite3.OperationalError:
        return {}  # table doesn't exist yet: no messages logged
    groups = defaultdict(lambda: {"ids": [], "count": 0})
    for row_id, char_id, text in rows:
        phrase = clean(text)
        if phrase:
            g = groups[(char_id, phrase)]
            g["ids"].append(row_id)
            g["count"] += 1
    return groups


def delete_ids(ids):
    with sqlite3.connect(DB_PATH) as db:
        db.executemany("DELETE FROM unmatched WHERE id = ?", [(i,) for i in ids])


def show_rules(char):
    print(f"\n=== {char['name']} ({char['id']}) rules ===")
    for i, rule in enumerate(char["rules"]):
        sample = ", ".join(rule["patterns"][:4])
        more = "..." if len(rule["patterns"]) > 4 else ""
        print(f"  {i:>2}: {sample}{more}")


def ask_lines(prompt):
    print(prompt + " (empty line to finish)")
    lines = []
    while True:
        line = input("  > ").strip()
        if not line:
            return lines
        lines.append(line)


def review():
    groups = fetch_unmatched()
    if not groups:
        print("Nothing to review. Chat with a character first!")
        return

    chars = {}
    last_shown = None
    items = sorted(groups.items(), key=lambda kv: (kv[0][0], -kv[1]["count"]))
    print(f"{len(items)} unmatched message(s) to review.")

    for (char_id, phrase), g in items:
        if not os.path.exists(char_path(char_id)):
            continue
        char = chars.setdefault(char_id, load_char(char_id))
        if char_id != last_shown:
            show_rules(char)
            last_shown = char_id

        print(f'\n[{char["name"]}] "{phrase}"  (seen {g["count"]}x)')
        choice = (
            input(
                "  number = add to that rule | n = new rule | i = ignore | s = skip | q = quit > "
            )
            .strip()
            .lower()
        )

        if choice == "q":
            break
        if choice in ("s", ""):
            continue
        if choice == "i":
            delete_ids(g["ids"])
            continue
        if choice == "n":
            extra = input("  extra patterns, comma separated (optional) > ")
            patterns = [phrase] + [clean(p) for p in extra.split(",") if clean(p)]
            replies = ask_lines("  Replies (use {user} for the name)")
            if not replies:
                print("  No replies given, skipped.")
                continue
            char["rules"].append({"patterns": patterns, "replies": replies})
        elif choice.isdigit() and int(choice) < len(char["rules"]):
            patterns = char["rules"][int(choice)]["patterns"]
            if phrase not in patterns:
                patterns.append(phrase)
        else:
            print("  Not understood, skipped.")
            continue

        save_char(char_id, char)  # save after every change, so quitting is safe
        delete_ids(g["ids"])
        print("  Saved.")

    print("\nDone.")


def test(char_id, message):
    from matcher import best_rules  # needs scikit-learn

    char = load_char(char_id)
    hits = best_rules(char, clean(message))
    if not hits:
        print("FALLBACK (no rule matched well enough)")
        return
    for i in hits:
        print(f"rule {i}: {', '.join(char['rules'][i]['patterns'][:5])}")


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "test":
        test(sys.argv[2], " ".join(sys.argv[3:]))
    else:
        review()
