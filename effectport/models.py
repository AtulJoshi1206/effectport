"""Optional provider-neutral embedding ranker. Only query and schema names leave the process."""
from functools import lru_cache
from math import hypot, isfinite, fsum


def embedding_ranker(embed, *, cache_size=512):
    """Wrap a text -> vector callable, scoped to one model and session."""
    @lru_cache(maxsize=cache_size)
    def unit(text):
        vector = tuple(map(float, embed(text.replace("_", " "))))
        length = hypot(*vector)
        if not length or not isfinite(length):
            raise ValueError("Invalid embedding")
        return tuple(v/length for v in vector)

    def rank(prompt, names):
        query = unit(prompt)

        def score(name):
            return fsum(a*b for a,b in zip(query, unit(name), strict=True))
        return sorted(names, key=score, reverse=True)

    return rank
