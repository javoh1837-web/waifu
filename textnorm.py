"""Clean chat messages so slang, short words, typos and stretched words ("heyyy") still match."""

import difflib
import re

APOSTROPHES = str.maketrans(
    {"’": "'", "‘": "'", "`": "'", "´": "'", "ʻ": "'", "ʼ": "'"}
)

CONTRACTIONS = [  # applied to English only (they would damage Uzbek o', g')
    (re.compile(r"\bwon't\b"), "will not"),
    (re.compile(r"\bcan't\b"), "can not"),
    (re.compile(r"n't\b"), " not"),
    (re.compile(r"'re\b"), " are"),
    (re.compile(r"'m\b"), " am"),
    (re.compile(r"'ll\b"), " will"),
    (re.compile(r"'ve\b"), " have"),
    (re.compile(r"'d\b"), " would"),
    (re.compile(r"'s\b"), " is"),
]

SLANG = {
    "en": {
        "hru": "how are you",
        "hbu": "how about you",
        "wbu": "what about you",
        "wyd": "what are you doing",
        "sup": "what is up",
        "wassup": "what is up",
        "whatsup": "what is up",
        "wsp": "what is up",
        "thx": "thanks",
        "thnx": "thanks",
        "tnx": "thanks",
        "thnks": "thanks",
        "ty": "thank you",
        "tysm": "thank you",
        "gm": "good morning",
        "gn": "good night",
        "gni": "good night",
        "gtg": "got to go",
        "g2g": "got to go",
        "brb": "be right back",
        "idk": "i do not know",
        "dunno": "i do not know",
        "ik": "i know",
        "u": "you",
        "ur": "your",
        "r": "are",
        "y": "why",
        "ya": "you",
        "pls": "please",
        "plz": "please",
        "k": "ok",
        "kk": "ok",
        "okay": "ok",
        "okey": "ok",
        "yeah": "yes",
        "yea": "yes",
        "yep": "yes",
        "yup": "yes",
        "nope": "no",
        "nah": "no",
        "luv": "love",
        "bc": "because",
        "cuz": "because",
        "coz": "because",
        "gonna": "going to",
        "wanna": "want to",
        "gotta": "got to",
        "omg": "oh my god",
        "im": "i am",
        "ive": "i have",
        "dont": "do not",
        "cant": "can not",
        "cannot": "can not",
        "wont": "will not",
        "didnt": "did not",
        "doesnt": "does not",
        "isnt": "is not",
        "arent": "are not",
        "wasnt": "was not",
        "whats": "what is",
        "thats": "that is",
        "hows": "how is",
        "youre": "you are",
        "theyre": "they are",
    },
    "uz": {
        "slm": "salom",
        "assalom": "assalomu",
        "aleykum": "alaykum",
        "raxmat": "rahmat",
        "rakhmat": "rahmat",
        "rxmt": "rahmat",
        "qalesan": "qalaysan",
        "qalaysiz": "qalaysan",
        "yaxshimisiz": "yaxshimisan",
        "kimsiz": "kimsan",
        "ismingiz": "isming",
        "qilyapsiz": "qilyapsan",
    },
}

LAUGH = re.compile(r"(?:ha|he|ja){2,}h?|l+o+l+|lmf?ao+|rofl|xd+")


def normalize(text, lang="en"):
    """Lowercase, expand slang and contractions, drop punctuation, shorten stretched letters."""
    t = text.lower().translate(APOSTROPHES)
    if lang == "en":
        for pattern, replacement in CONTRACTIONS:
            t = pattern.sub(replacement, t)
    t = t.replace("'", "")  # also makes Uzbek "ko'raman" and "koraman" the same word
    t = re.sub(r"[^\w\s]|_", " ", t)
    t = re.sub(r"([^\W\d_])\1{2,}", r"\1\1", t)  # "heyyyy" -> "heyy"
    slang = SLANG.get(lang, {})
    words = []
    for word in t.split():
        if LAUGH.fullmatch(word):
            word = "lol"
        elif word not in slang:
            shortened = re.sub(r"(.)\1+", r"\1", word)  # "okayy" -> "okay"
            if shortened in slang:
                word = shortened
        words.extend(slang.get(word, word).split())
    return " ".join(words)


def fix_typos(text, vocab):
    """Replace words that are not in `vocab` by the closest known word ("thnaks" -> "thanks", "heyy" -> "hey")."""
    if not vocab:
        return text
    fixed = []
    for word in text.split():
        stretched = re.search(r"([^\W\d_])\1", word) is not None
        if (
            word in vocab
            or word.isdigit()
            or len(word) < 3
            or (len(word) < 4 and not stretched)
        ):
            fixed.append(word)
            continue
        match = difflib.get_close_matches(
            word, vocab, n=1, cutoff=0.75 if stretched else 0.85
        )
        fixed.append(match[0] if match else word)
    return " ".join(fixed)
