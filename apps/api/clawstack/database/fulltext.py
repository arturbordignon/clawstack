import re

_WORD = re.compile(r"\w+")


def keyword_query(text: str, *, max_words: int = 20) -> str:
    """Turn free text into a ``websearch_to_tsquery`` OR query, so a match does not
    need every word of the request."""
    words = [w for w in _WORD.findall(text) if len(w) > 2]
    return " or ".join(words[:max_words])
