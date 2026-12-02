"""Matching a bank's counterparty name to a remembered category.

Banks name one shop many ways: LIDLVANTAATAMMISTO, Lidl Vantaa-Tammisto,
LIDLMAVERICK. A rule therefore stores the *beginning* of a normalised name
("lidl") and matches every name that starts with it."""

MIN_PATTERN = 3


def normalize(text):
    """Lowercase letters only; digits, punctuation and spacing collapse to one
    space. 'K-market Kartanonkoski 12' and 'K MARKET KARTANONKOSKI' meet."""
    letters = "".join(ch.lower() if ch.isalpha() else " " for ch in text or "")
    return " ".join(letters.split())


def suggest_pattern(name, other_names):
    """The shortest beginning of `name` (at least four characters) that some
    other name also starts with, which is usually the chain ("lidl"). With no
    such overlap the whole name is the safest guess. The user can edit it, and
    sees how many rows it would catch before saving."""
    name = normalize(name)
    others = {normalize(other) for other in other_names} - {name}
    for length in range(4, len(name) + 1):
        prefix = name[:length].strip()
        if len(prefix) >= MIN_PATTERN and any(o.startswith(prefix) for o in others):
            return prefix
    return name


def best_rule(rules, counterparty):
    """The rule with the longest matching pattern: 'lidl vantaa' beats 'lidl'."""
    name = normalize(counterparty)
    if not name:
        return None
    matching = [rule for rule in rules if name.startswith(rule.pattern)]
    return max(matching, key=lambda rule: len(rule.pattern), default=None)
