"""Find how the transcript actually spells the user's name.

Whisper often writes a name differently from how the user typed it:
"Juanbananas" for "Juan bananas", "Carla" for "Karla" or "Carlos Annal" for
"Carlos anal". These variants are recovered from the transcript itself so every
quote stays literal; only spellings that sound the same in Spanish are accepted.
"""
import re
import unicodedata

WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def fold(value):
    return "".join(c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c))


def phonetic(word):
    """Spanish sound key: c/k/qu, s/z/c(e,i), b/v, y/ll, silent h and doubled letters."""
    w = fold(word)
    w = w.replace("ch", "\0").replace("qu", "k").replace("ll", "y").replace("w", "b")
    w = re.sub(r"c(?=[ei])", "s", w)
    w = re.sub(r"g(?=[ei])", "j", w)
    w = w.replace("c", "k").replace("z", "s").replace("v", "b").replace("h", "").replace("\0", "ch")
    return re.sub(r"(.)\1+", r"\1", w)


def _distance(a, b):
    if abs(len(a) - len(b)) > 1:
        return 2
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def _same_first(word, expected):
    # First names must sound identical: "Juan" and "Juana" are different people.
    return phonetic(word) == phonetic(expected)


def _same_other(word, expected):
    a, b = phonetic(word), phonetic(expected)
    return a == b or (min(len(a), len(b)) >= 4 and _distance(a, b) <= 1)


COMMON_STARTS = set("""primero primera segundo segunda tercero ahora entonces bueno ok okay vale y o tu el la los
las lo que por para como cuando una un esa ese eso esta este esto otra otro si no ya pues oye mira hola gracias
vas tienes debes te tambien ademas luego despues hay es""".split())


def _looks_like_surname(word, text):
    """A capitalized word after the first name that is not just a sentence start."""
    if not word[:1].isupper() or fold(word) in COMMON_STARTS:
        return False
    # Whisper capitalizes sentence starts; a word also written in lowercase is not a surname.
    return not re.search(r"(?<!\w)" + re.escape(word.lower()) + r"(?!\w)", text)


def name_aliases(user_name, text):
    """Literal spellings in text that refer to user_name, longest first (user_name included)."""
    expected = WORD.findall(user_name)
    if not expected:
        return [user_name.strip()]
    words = [(m.group(), m.start(), m.end()) for m in WORD.finditer(text)]
    found, bare, conflict = set(), set(), False
    compact = phonetic("".join(expected))
    for i, (word, start, _) in enumerate(words):
        window = words[i:i + len(expected)]
        if (len(window) == len(expected) and _same_first(window[0][0], expected[0])
                and all(_same_other(w[0], e) for w, e in zip(window[1:], expected[1:]))):
            found.add(text[start:window[-1][2]])
            continue
        for size in range(1, 4):
            group = words[i:i + size]
            if len(group) == size and size != len(expected) and phonetic("".join(w[0] for w in group)) == compact:
                found.add(text[start:group[-1][2]])
        if len(expected) > 1 and _same_first(word, expected[0]):
            # A surname follows directly; "Juan, Carlos y Mariana" lists people instead.
            adjacent = i + 1 < len(words) and not text[words[i][2]:words[i + 1][1]].strip()
            following = words[i + 1][0] if adjacent else ""
            if _looks_like_surname(following, text) and not _same_other(following, expected[1]):
                conflict = True  # Another person with the same first name.
            else:
                bare.add(text[start:words[i][2]])
    if not conflict:
        found |= bare
    found.discard("")
    return sorted({user_name.strip(), *found}, key=lambda value: (-len(value), value))


def alias_pattern(aliases):
    return "|".join(re.escape(alias) for alias in sorted(set(aliases), key=len, reverse=True))


def mentions(text, aliases):
    folded = " ".join(fold(text).split())
    return any(re.search(r"(?<!\w)" + re.escape(" ".join(fold(a).split())) + r"(?!\w)", folded) for a in aliases)


def is_alias(name, aliases):
    target = " ".join(fold(name or "").split())
    return bool(target) and any(target == " ".join(fold(a).split()) for a in aliases)
