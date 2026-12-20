"""Pick the best-matching rules for a message using scikit-learn.

Every pattern from a character's rules becomes a tiny "document". We turn them
into TF-IDF vectors over character n-grams, then compare the user's message to
each pattern with cosine similarity. Character n-grams mean typos ("helo"),
word endings and Uzbek suffixes still match, with no stemming or language data.
"""

from sklearn.feature_extraction.text import TfidfVectorizer

THRESHOLD = 0.35  # below this, nothing matched well enough -> use the fallback
TIE_MARGIN = 0.02  # rules this close to the best score count as tied

_cache = {}  # (character id, file mtime) -> Matcher


class Matcher:
    def __init__(self, character):
        self.phrases = []
        self.rule_ids = []
        for i, rule in enumerate(character["rules"]):
            for pattern in rule["patterns"]:
                self.phrases.append(pattern.lower())
                self.rule_ids.append(i)

        self.vectorizer = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True
        )
        self.matrix = self.vectorizer.fit_transform(self.phrases)

    def best_rules(self, text):
        """Return indexes of the best rules (several if tied), or [] if no match."""
        query = self.vectorizer.transform([text])
        sims = (self.matrix @ query.T).toarray().ravel()

        per_rule = {}  # rule index -> best similarity among its patterns
        for rule_id, sim in zip(self.rule_ids, sims):
            if sim > per_rule.get(rule_id, 0.0):
                per_rule[rule_id] = sim

        if not per_rule:
            return []
        top = max(per_rule.values())
        if top < THRESHOLD:
            return []
        return [r for r, s in per_rule.items() if s >= top - TIE_MARGIN]


def best_rules(character, text):
    """Cached per character; rebuilt automatically when its JSON file changes."""
    key = (character["id"], character.get("_mtime"))
    matcher = _cache.get(key)
    if matcher is None:
        _cache.clear() if len(_cache) > 50 else None
        matcher = _cache[key] = Matcher(character)
    return matcher.best_rules(text)
