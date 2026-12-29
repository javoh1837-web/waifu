"""Build data/<language>.csv (prompt,response,category) from the open-source ChatterBot corpus (MIT license).

    pip install chatterbot-corpus pyyaml
    python scripts/build_dataset.py english          # also: russian, turkish, japanese, ...

Each conversation in the corpus is a list of utterances; consecutive utterances become (prompt, response) pairs.
You can also write your own CSV with the same columns and drop it in data/.
"""

import csv
import re
import sys
from pathlib import Path

import chatterbot_corpus
import yaml

# Lines where the corpus bot talks about being a bot would break a character's identity.
SELF_REF = re.compile(
    r"chatterbot|\bi am (just )?(a|an) (robot|bot|computer|program|machine|artificial)|"
    r"\bas a (robot|bot|computer|program)\b|\bmy (software|programming|code)\b|\bi was (made|created|programmed)\b|"
    r"artificial (mind|intelligence|brain)|\bmy (programmers?|creators?)\b|```|\bsoftware\b|cannot actually|"
    r"\bi (do not|don't|cannot|can't) have (feelings|a body|emotions)|\bnot (a )?human\b|"
    r"\b(robots?|hardware|programmed|electricity|circuits?|processor|algorithms?)\b",
    re.I,
)
SKIP_CATEGORIES = {"botprofile", "profile", "AI", "coding", "tech support", "computers"}
MAX_LEN = 220


def clean(value):
    return re.sub(r"\s+", " ", str(value)).strip()


def main(language):
    root = Path(chatterbot_corpus.__file__).parent / "data" / language
    if not root.is_dir():
        sys.exit(
            f"No corpus for '{language}'. Folders: "
            + ", ".join(sorted(p.name for p in root.parent.iterdir()))
        )

    seen, rows = set(), []
    for path in sorted(root.glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        category = (doc.get("categories") or [path.stem])[0]
        if category in SKIP_CATEGORIES:
            continue
        for convo in doc.get("conversations", []):
            for prompt, response in zip(convo, convo[1:]):
                prompt, response = clean(prompt), clean(response)
                if len(prompt) < 2 or len(response) < 2 or len(response) > MAX_LEN:
                    continue
                if SELF_REF.search(prompt) or SELF_REF.search(response):
                    continue
                if (prompt.lower(), response.lower()) in seen:
                    continue
                seen.add((prompt.lower(), response.lower()))
                rows.append((prompt, response, category))

    out = Path(__file__).resolve().parent.parent / "data" / f"{language}.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["prompt", "response", "category"])
        writer.writerows(rows)
    print(f"{len(rows)} pairs -> {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "english")
