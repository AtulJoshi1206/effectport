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


def openai_ranker(client, *, model, cache_size=512):
    """Build a schema ranker from a caller-owned synchronous OpenAI client."""
    def embed(text):
        return client.embeddings.create(model=model, input=text).data[0].embedding
    return embedding_ranker(embed, cache_size=cache_size)


def gemini_ranker(client, *, model, cache_size=512):
    """Build a schema ranker from a caller-owned synchronous google-genai client."""
    def embed(text):
        return client.models.embed_content(model=model, contents=text).embeddings[0].values
    return embedding_ranker(embed, cache_size=cache_size)
