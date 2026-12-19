"""Small keyword search over FAQs. It prefers returning nothing to returning a near miss."""
import re

STOPWORDS = set("""a an the is are was were do does did i my me we our you your can could should would how what
when where who why which to of in on for and or it this that if there any about get have has be will tell please
need want know much many with at by from""".split())
SYNONYMS = {"fees": "fee", "price": "fee", "cost": "fee", "pricing": "fee", "holiday": "break",
            "holidays": "break", "vacation": "break", "duration": "long", "length": "long",
            "schedule": "held", "timing": "held", "switch": "change", "replace": "change", "money": "fee"}


def _stem(word):
    word = SYNONYMS.get(word, word)
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    return word[:-1] if word.endswith("e") and len(word) > 3 else word


def tokens(text):
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS}


def latest_per_question(faqs):
    """When two entries ask the same question, only the most recently updated one is current."""
    best = {}
    for faq in faqs:
        key = " ".join(re.findall(r"[a-z0-9]+", faq["question"].lower()))
        if key not in best or faq["updated_at"] > best[key]["updated_at"]:
            best[key] = faq
    return list(best.values())


def search(faqs, query, limit=3):
    wanted = tokens(query)
    if not wanted:
        return []
    scored = []
    for faq in latest_per_question(faqs):
        in_question = tokens(faq["question"])
        anywhere = in_question | tokens(faq["answer"])
        hit_q, hit_any = wanted & in_question, wanted & anywhere
        # Needs at least one word from the question and 60% of the query words somewhere.
        if hit_q and len(hit_any) * 5 >= len(wanted) * 3:
            scored.append((3 * len(hit_q) + len(hit_any - hit_q), faq))
    scored.sort(key=lambda t: t[1]["faq_id"])                        # three stable sorts:
    scored.sort(key=lambda t: t[1]["updated_at"], reverse=True)      # best score first,
    scored.sort(key=lambda t: -t[0])                                 # then newest, then id
    return [f for _, f in scored[:limit]]
