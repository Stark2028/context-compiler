import hashlib
import json
import math
import os
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .models import Chunk
from .storage import Store

CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+")
STOP = set("a an the and or for to in of on at by are is was were be been do does did if it its should "
           "could would can what which who where when why how please find summarize compare tell me "
           "document describe explain with from about we you they their this that".split())
MODEL_PATH = os.getenv("CC_EMBEDDING_MODEL", "")


def terms(text: str) -> list[str]:
    result = []
    text = unicodedata.normalize("NFKC", text).casefold()
    # Retain Devanagari combining marks inside words.
    for word in re.findall(r"(?:[^\W_]|[\u0900-\u0963])+(?:[_-](?:[^\W_]|[\u0900-\u0963])+)*", text):
        if CJK.fullmatch(word):
            result.extend([word] if len(word) == 1 else (word[i:i+2] for i in range(len(word)-1)))
            continue
        for part in dict.fromkeys([word, *re.split(r"[_-]", word)]):
            if part in STOP or (len(part) < 2 and not part.isdecimal()):
                continue
            result.append(part[:-1] if len(part) > 4 and part.endswith("s") and not part.endswith("ss") else part)
    return result


def facets(query: str) -> list[tuple[str, set[str]]]:
    parts = re.split(r"[?;\n]+|\s+(?:and|also|versus|vs\.?)\s+|\s*,\s*(?:then|and)\s+", query, flags=re.I)
    result = [(part.strip(" .,:"), set(terms(part))) for part in parts if terms(part)]
    return result[:6] or [(query, set())]


class BM25:
    def __init__(self, corpus: list[list[str]]):
        self.postings = defaultdict(list)
        self.lengths = [len(row) for row in corpus]
        self.avg = max(1, sum(self.lengths) / max(1, len(corpus)))
        for index, row in enumerate(corpus):
            for word, frequency in Counter(row).items():
                self.postings[word].append((index, frequency))

    def scores(self, query: set[str]) -> dict[int, float]:
        scores = defaultdict(float)
        for term in sorted(query):
            posting = self.postings.get(term, ())
            idf = math.log1p((len(self.lengths) - len(posting) + 0.5) / (len(posting) + 0.5))
            for index, frequency in posting:
                normalization = 1.2 * (0.25 + 0.75 * self.lengths[index] / self.avg)
                scores[index] += idf * frequency * 2.2 / (frequency + normalization)
        return dict(scores)


def grams(words: list[str]) -> Counter:
    result = Counter()
    for word in set(words):
        padded = f"_{word}_"
        result.update(padded[i:i + 3] for i in range(len(word)))
    return result


def cosine(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def spelling_similarity(query: list[str], document: list[str]) -> float:
    return gram_similarity(grams(query), grams(document))


def gram_similarity(query: Counter, document: Counter) -> float:
    score = sum(query[g] * document[g] for g in query.keys() & document.keys())
    norm = math.sqrt(sum(x*x for x in query.values()) * sum(x*x for x in document.values()))
    return score / norm if norm else 0.0


@lru_cache(maxsize=1)
def local_model():
    from sentence_transformers import SentenceTransformer

    path = Path(MODEL_PATH)
    if not path.is_dir():
        raise ValueError("Use the path of a downloaded embedding model.")
    return SentenceTransformer(str(path.resolve()), local_files_only=True, trust_remote_code=False)


def semantic_scores(query: str, texts: list[str], store: Store | None) -> list[float] | None:
    if not MODEL_PATH:
        return None
    try:
        model = local_model()
        keys = [hashlib.sha256(f"{MODEL_PATH}:{text}".encode()).hexdigest() for text in texts]
        cached = {}
        if store:
            with store.connect() as db:
                for batch in range(0, len(keys), 400):
                    page = keys[batch:batch + 400]
                    cached.update((row[0], json.loads(row[1])) for row in db.execute(
                        "SELECT key, data FROM embeddings WHERE key IN (" + ",".join("?" for _ in page) + ")", page
                    ))
        missing = {key: text for key, text in zip(keys, texts) if key not in cached}
        if missing:
            vectors = model.encode(list(missing.values()), normalize_embeddings=True, show_progress_bar=False)
            additions = dict(zip(missing, vectors.tolist()))
            if store:
                with store.connect() as db:
                    db.executemany("INSERT OR IGNORE INTO embeddings VALUES (?,?)",
                                   ((key, json.dumps(value)) for key, value in additions.items()))
            cached.update(additions)
        query_vector = model.encode([query], normalize_embeddings=True, show_progress_bar=False)[0].tolist()
        return [cosine(query_vector, cached[key]) for key in keys]
    except (ImportError, OSError, RuntimeError, ValueError):
        return None


@dataclass
class Candidate:
    index: int
    chunk: Chunk
    score: float
    matching: set[str]
    facet_scores: dict[int, float]
    lexical: float = 0
    secondary: float = 0

    def detail(self) -> dict:
        return {
            "score": round(self.score, 5), "matched_terms": sorted(self.matching),
            "facets": sorted(self.facet_scores), "bm25_score": round(self.lexical, 4),
            "secondary_score": round(self.secondary, 4),
            "explanation": "; ".join(filter(None, [
                f"Matched {', '.join(sorted(self.matching)[:8])}" if self.matching else "",
                f"Aligned with {len(self.facet_scores)} task facet(s)" if self.facet_scores else "",
                f"Similarity {self.secondary:.2f}" if self.secondary else "",
            ])) or "No ranking evidence",
        }


def rank(chunks: list[Chunk], query: str, mode: str, use_semantic: bool, store: Store | None = None):
    plan = facets(query)
    texts = [f"{chunk.heading}\n{chunk.content}" for chunk in chunks]
    corpus = [terms(text) + terms(chunk.heading) for text, chunk in zip(texts, chunks)]
    index = BM25(corpus)
    all_terms = set().union(*(words for _, words in plan))
    lexical = index.scores(all_terms)
    lexical_order = sorted(lexical, key=lambda i: (-lexical[i], i))
    scores_by_facet = [index.scores(words) for _, words in plan]
    facet_scales = [max(scores.values(), default=1) for scores in scores_by_facet]
    backend = "BM25"
    secondary = {}
    if mode in {"hybrid", "coverage"} and use_semantic:
        embeddings = semantic_scores(query, texts, store)
        if embeddings is not None:
            backend = "BM25 + local embeddings"
            secondary = {i: score for i, score in enumerate(embeddings) if score >= 0.35}
        else:
            backend = "BM25 + character trigrams"
            query_grams = grams(list(all_terms))
            secondary = {i: score for i, words in enumerate(corpus)
                         if (score := gram_similarity(query_grams, grams(words))) >= (0.23 if i in lexical else 0.30)}
    secondary_order = sorted(secondary, key=lambda i: (-secondary[i], i))
    scale = max(lexical.values(), default=1)
    fusion = defaultdict(float)
    for weight, order in [(1.0, lexical_order), (0.60, secondary_order)]:
        for position, i in enumerate(order, 1):
            fusion[i] += weight / (35 + position)
    candidates = []
    for i, chunk in enumerate(chunks):
        matching = all_terms.intersection(corpus[i])
        per_facet = {}
        for facet_index, (_, words) in enumerate(plan):
            score = scores_by_facet[facet_index].get(i, 0)
            strength = score / facet_scales[facet_index]
            if strength >= 0.45 and len(words & matching) / max(1, len(words)) >= 0.25:
                per_facet[facet_index] = strength
        lexical_strength = lexical.get(i, 0) / scale
        fused_rank = fusion.get(i, 0) * 36 / 1.60
        value = 0.55 * lexical_strength + 0.30 * fused_rank + 0.15 * secondary.get(i, 0) if secondary else lexical_strength
        candidates.append(Candidate(i, chunk, value, matching, per_facet, lexical.get(i, 0), secondary.get(i, 0)))
    return sorted(candidates, key=lambda item: (-item.score, item.index)), plan, backend
