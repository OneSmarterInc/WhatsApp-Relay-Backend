"""Conservative topic aliases shared by candidate retrieval and excerpt lookup."""
import re
import unicodedata

ALIASES = (
    {'meeting', 'meetings', 'call', 'calls', 'conference', 'बैठक', 'मीटिंग'},
    {'payment', 'payments', 'paid', 'pay', 'भुगतान'},
    {'trip', 'trips', 'travel', 'journey', 'यात्रा', 'safar'},
)


def words(text):
    return set(re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', text).casefold()))


def expand(terms):
    result = set(terms)
    for aliases in ALIASES:
        if result & aliases:
            result |= aliases
    return result


def topic_matches(terms, text):
    tokens = words(text)
    terms = list(terms)
    # Descriptor words are optional for named-project lookups, not for a bare "project" query.
    meaningful = [term for term in terms if term not in {'project', 'projects'}]
    if meaningful:
        terms = meaningful
    # Match split/compound names ("self pay" -> "selfpay") on whole tokens only.
    # Never substring-match "pay" to "payment" or guess arbitrary fuzzy names.
    i = 0
    while i < len(terms):
        joined = next((size for size in (3, 2) if i+size <= len(terms) and ''.join(terms[i:i+size]) in tokens), 0)
        if joined:
            i += joined
        elif expand({terms[i]}) & tokens:
            i += 1
        else:
            return False
    return bool(terms)
