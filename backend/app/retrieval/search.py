from __future__ import annotations

from ..ingestion.chunker import TextChunk
from .embeddings import EmbeddingEncoder, SentenceTransformerEncoder
from .vector_store import FaissVectorStore, SearchResult


class SemanticSearch:
    """Index Milestone 2 chunks and retrieve them with a natural-language query."""

    def __init__(self, encoder: EmbeddingEncoder | None = None) -> None:
        self.encoder = encoder if encoder is not None else SentenceTransformerEncoder()
        self.store = FaissVectorStore(self.encoder.dimension)

    def index_chunks(self, chunks: list[TextChunk]) -> None:
        if not chunks:
            return
        embeddings = self.encoder.encode([chunk.text for chunk in chunks])
        self.store.add(embeddings, chunks)

    def _snapshot(self):
        return self.store._snapshot()

    def _restore(self, snapshot) -> None:
        self.store._restore(snapshot)

    def _load_index(self, index, chunks: list[TextChunk]) -> None:
        self.store._load(index, chunks)

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        query_embedding = self.encoder.encode([query])
        return self.store.search(query_embedding, top_k)
