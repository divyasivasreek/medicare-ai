"""Retrieval-Augmented Generation (RAG) over the trusted thyroid knowledge base.

Uses Sentence Transformers + FAISS when they are installed. If they are not
available (for example on a small Streamlit Cloud instance), it falls back to a
lightweight keyword-overlap retriever so the app keeps working.
"""

import math
import os
import re
from collections import Counter

KNOWLEDGE_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "thyroid_knowledge.md",
)

_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "what", "how",
    "do", "does", "i", "my", "me", "it", "this", "that", "for", "with", "on",
    "be", "can", "about", "by", "as", "at", "from", "if",
}


def _tokenize(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOPWORDS]


def load_chunks(path=KNOWLEDGE_FILE):
    """Split the markdown knowledge base into titled sections."""
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    chunks = []
    for block in re.split(r"\n(?=# )", content):
        block = block.strip()
        if not block:
            continue
        title, _, body = block.partition("\n")
        chunks.append({"title": title.lstrip("# ").strip(), "text": body.strip()})
    return chunks


class KnowledgeBase:
    def __init__(self, path=KNOWLEDGE_FILE):
        self.chunks = load_chunks(path)
        self._docs = [_tokenize(c["title"] + " " + c["text"]) for c in self.chunks]
        self._df = Counter()
        for tokens in self._docs:
            self._df.update(set(tokens))
        self._n = len(self._docs)

        self._embedder = None
        self._index = None
        try:  # Optional dense retrieval
            from sentence_transformers import SentenceTransformer
            import faiss
            import numpy as np

            self._embedder = SentenceTransformer("all-MiniLM-L6-v2")
            texts = [c["title"] + ". " + c["text"] for c in self.chunks]
            vectors = self._embedder.encode(texts, normalize_embeddings=True)
            self._index = faiss.IndexFlatIP(vectors.shape[1])
            self._index.add(np.asarray(vectors, dtype="float32"))
        except Exception:
            self._embedder = None
            self._index = None

    @property
    def mode(self):
        return "FAISS semantic search" if self._index is not None else "keyword search"

    def _keyword_scores(self, query):
        q_tokens = _tokenize(query)
        scores = []
        for tokens in self._docs:
            tf = Counter(tokens)
            score = 0.0
            for t in set(q_tokens):
                if t in tf:
                    idf = math.log((self._n + 1) / (self._df[t] + 1)) + 1
                    score += (1 + math.log(tf[t])) * idf
            scores.append(score)
        return scores

    def search(self, query, k=3):
        """Return the top-k most relevant knowledge chunks for a query."""
        if self._index is not None:
            import numpy as np

            qv = self._embedder.encode([query], normalize_embeddings=True)
            sims, idxs = self._index.search(np.asarray(qv, dtype="float32"), k)
            return [
                self.chunks[int(i)]
                for i, s in zip(idxs[0], sims[0])
                if i >= 0 and s > 0.2
            ]

        scores = self._keyword_scores(query)
        ranked = sorted(range(self._n), key=lambda i: scores[i], reverse=True)
        return [self.chunks[i] for i in ranked[:k] if scores[i] > 0]
