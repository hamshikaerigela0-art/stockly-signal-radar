"""Split a document into sentences, and check that a quote is really in the source.

Every sentence is an exact slice of the document text, so a quote taken from a
sentence is always word for word."""

import re

_SENT_END = re.compile(r"(?<=[.!?;])\s+(?=[A-Z0-9\"'(•\-])")

_TRANSLATE = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", " ": " ", "•": " ",
})


def sentences(text: str) -> list[str]:
    out = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        for part in _SENT_END.split(line):
            part = part.strip()
            if len(part) >= 15:
                out.append(part)
    return out


def normalize(s: str) -> str:
    """Only cosmetic differences are ignored: curly quotes, dashes, spaces.
    Words, word order and spelling must still match exactly."""
    return re.sub(r"\s+", " ", (s or "").translate(_TRANSLATE)).strip()


def quote_in_source(quote: str, title: str, text: str) -> bool:
    """No quote, no signal: the quote must appear word for word in the source."""
    q = normalize(quote).strip(" .\"'")
    if len(q.split()) < 3:
        return False
    return q in normalize(title + "\n" + text)


def window(sentence: str, start: int, end: int, max_len: int = 300) -> str:
    """Shorten a long sentence around the hit, cutting at word boundaries.
    The result is still an exact slice of the sentence."""
    if len(sentence) <= max_len:
        return sentence
    pad = (max_len - (end - start)) // 2
    a, b = max(0, start - pad), min(len(sentence), end + pad)
    while a > 0 and not sentence[a - 1].isspace():
        a += 1
    while b < len(sentence) and not sentence[b].isspace():
        b -= 1
    return sentence[a:b].strip()
