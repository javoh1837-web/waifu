"""Reply by finding the most similar prompt in a real dialogue dataset (TF-IDF + cosine similarity)."""

import csv
import os
import random

try:
    from sklearn.feature_extraction.text import (ENGLISH_STOP_WORDS,
                                                 TfidfVectorizer)
    from sklearn.metrics.pairwise import linear_kernel
except ImportError:  # scikit-learn is optional; callers fall back to scripted replies
    TfidfVectorizer = linear_kernel = None
    ENGLISH_STOP_WORDS = frozenset()

TOKEN = r"(?u)\b\w+\b"
MIN_OVERLAP = 0.6  # share of content words two sentences must have in common (Jaccard)
EXACT_ONLY = 0.95  # for messages made only of filler words ("how are you"): near-exact match needed


def content_words(text):
    return {w for w in text.split() if w not in ENGLISH_STOP_WORDS}


import textnorm

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
_cache = {}


class Index:
    def __init__(self, path, lang):
        self.lang = lang
        self.mtime = os.path.getmtime(path)
        self.prompts, self.responses = [], []
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                prompt, response = (row.get("prompt") or "").strip(), (
                    row.get("response") or ""
                ).strip()
                if prompt and response:
                    self.prompts.append(prompt)
                    self.responses.append(response)
        clean = [textnorm.normalize(p, lang) for p in self.prompts]
        self.words = [content_words(p) for p in clean]
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, token_pattern=TOKEN
        )
        self.matrix = self.vectorizer.fit_transform(clean)
        self.vocab = {w for w in self.vectorizer.vocabulary_ if " " not in w}


def get_index(dataset, lang="en"):
    """Load data/<dataset>.csv once; rebuild automatically when the file changes."""
    if TfidfVectorizer is None:
        return None
    path = os.path.join(DATA_DIR, f"{dataset}.csv")
    if not os.path.isfile(path):
        return None
    cached = _cache.get((dataset, lang))
    if cached is None or cached.mtime != os.path.getmtime(path):
        cached = _cache[(dataset, lang)] = Index(path, lang)
    return cached


def best_reply(dataset, text, min_score=0.55, avoid=None, lang="en"):
    """Return the response of the closest dataset prompt, or None if nothing is similar enough."""
    index = get_index(dataset, lang)
    if index is None:
        return None
    query = textnorm.fix_typos(textnorm.normalize(text, lang), index.vocab)
    if not query:
        return None
    scores = linear_kernel(index.vectorizer.transform([query]), index.matrix).ravel()
    query_words = content_words(query)

    def acceptable(i):
        if scores[i] < min_score:
            return False
        if not query_words:  # only filler words: accept (near) exact matches only
            return scores[i] >= EXACT_ONLY
        common = len(query_words & index.words[i])
        return common / len(query_words | index.words[i]) >= MIN_OVERLAP

    ranked = [i for i in scores.argsort()[::-1][:25] if acceptable(i)]
    if not ranked:
        return None
    best = scores[ranked[0]]
    # every acceptable prompt about as close as the best one; pick among their responses for variety
    candidates = {index.responses[i] for i in ranked if scores[i] >= best - 0.03}
    options = [r for r in candidates if r != avoid] or list(candidates)
    return random.choice(options)
