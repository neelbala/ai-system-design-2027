"""Version 2 of the library: a sentence-embedding model and the Chroma vector database.

What changed from version 1
  1. Meaning comes from all-MiniLM-L6-v2, which reads whole sentences. Version 1 averaged single words,
     so "leave less than 20 percent" looked like "parental leave".
  2. Vectors live in Chroma, on disk. The access and trust filter runs INSIDE the database.
  3. "Not found" is a similarity cut-off, instead of counting shared words.
"""
from __future__ import annotations
import hashlib, logging, sys, uuid
from .library import HERE, USERS, Chunk, Library

STORE = HERE / "data" / "chroma"
CUTOFF = 0.25      # midpoint between answerable and unanswerable in questions.json; questions_fresh.json was not used
_cache: dict[str, list[float]] = {}
_embedder = None


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Sentence -> 384 numbers. The first use downloads the model (about 80 MB) from Chroma, then it works offline."""
    global _embedder
    if _embedder is None:
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
        _embedder = ONNXMiniLM_L6_V2(preferred_providers=["CPUExecutionProvider"])
    new = list(dict.fromkeys(t for t in texts if t not in _cache))
    if new: _cache.update(zip(new, ([float(x) for x in v] for v in _embedder(new))))
    return [_cache[t] for t in texts]


class SmartLibrary(Library):
    name = "v2: sentence model + Chroma"

    def __init__(self, chunks: list[Chunk] | None = None, cutoff: float = CUTOFF):
        super().__init__(chunks); self.cutoff = cutoff
        import chromadb
        from chromadb.config import Settings
        logging.getLogger("chromadb").setLevel(logging.ERROR)
        texts = [f"{c.title}. {c.heading}. {c.text}" for c in self.chunks]
        quiet = Settings(anonymized_telemetry=False)
        if chunks is None:      # the real library: keep it on disk, rebuild only when a document changes
            name = "docs-" + hashlib.sha256(repr(self.chunks).encode()).hexdigest()[:16]
            db = chromadb.PersistentClient(path=str(STORE), settings=quiet)
        else:                   # a test library: memory only
            name, db = f"test-{uuid.uuid4().hex[:12]}", chromadb.EphemeralClient(settings=quiet)
        self.store = db.get_or_create_collection(name, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None)
        if self.store.count() != len(texts):
            self.store.upsert(ids=[str(i) for i in range(len(texts))], documents=texts, embeddings=embed_texts(texts),
                metadatas=[{"doc": c.doc_id, "access": c.access, "status": c.status, "trust": c.trust, "suspicious": c.suspicious} for c in self.chunks])
            if chunks is None:
                for old in db.list_collections():
                    if old.name.startswith("docs-") and old.name != name: db.delete_collection(old.name)

    def nearest(self, q: str, user: str, k: int, safe: bool = True) -> list[tuple[int, float]]:
        """Ask Chroma. 'where' is the safeguard: rows this user can't see are never compared at all."""
        where = {"$and": [{"access": {"$in": sorted(USERS[user]["groups"])}}, {"status": "current"},
                          {"trust": "controlled"}, {"suspicious": False}]} if safe else None
        r = self.store.query(query_embeddings=embed_texts([q]), n_results=min(k, len(self.chunks)), where=where, include=["distances"])
        return [(int(i), 1 - d) for i, d in zip(r["ids"][0], r["distances"][0])]

    def search(self, q, user, k=3, mode="hybrid", safe=True):
        if mode == "keyword": return super().search(q, user, k, "keyword", safe)
        near = self.nearest(q, user, len(self.chunks), safe)
        if mode == "meaning": return [(self.chunks[i], s) for i, s in near[:k]]
        kw = self.keyword_scores(q); score = {i: 1 / (60 + rank) for rank, (i, _) in enumerate(near)}
        for rank, i in enumerate(sorted(score, key=lambda i: -kw[i])):
            if kw[i] > 0: score[i] += 1 / (60 + rank)
        return [(self.chunks[i], score[i]) for i in sorted(score, key=lambda i: -score[i])[:k]]

    def best_similarity(self, q, user) -> float:
        near = self.nearest(q, user, 1); return near[0][1] if near else 0.0

    def covers(self, q, hits, user="sam") -> bool: return bool(hits) and self.best_similarity(q, user) >= self.cutoff


def open_library(chunks=None) -> Library:
    """Version 2 if it can start, otherwise version 1, and say so."""
    try: return SmartLibrary(chunks)
    except Exception as e:
        print(f"[policy desk] Sentence model not available ({type(e).__name__}: {str(e)[:120]}). Using version 1 search.", file=sys.stderr)
        return Library(chunks)
