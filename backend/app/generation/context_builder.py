from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class RetrievalResult(Protocol):
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    text: str


@dataclass(frozen=True)
class Source:
    source_id: str
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    text: str
    score: float | None = None
    semantic_rank: int | None = None
    bm25_rank: int | None = None
    semantic_score: float | None = None
    bm25_score: float | None = None


@dataclass(frozen=True)
class BuiltContext:
    text: str
    sources: tuple[Source, ...]


def build_context(results: list[RetrievalResult]) -> BuiltContext:
    sources: list[Source] = []
    sections: list[str] = []
    for index, result in enumerate(results, start=1):
        source_id = f"S{index}"
        source = Source(
            source_id=source_id,
            document_id=result.document_id,
            filename=result.filename,
            page_number=result.page_number,
            chunk_id=result.chunk_id,
            text=result.text,
            score=getattr(result, "score", None),
            semantic_rank=getattr(result, "semantic_rank", None),
            bm25_rank=getattr(result, "bm25_rank", None),
            semantic_score=getattr(result, "semantic_score", None),
            bm25_score=getattr(result, "bm25_score", None),
        )
        sources.append(source)
        sections.append(
            f"--- SOURCE {source_id} ---\n"
            f"document_id: {source.document_id}\n"
            f"filename: {source.filename}\n"
            f"page_number: {source.page_number}\n"
            f"chunk_id: {source.chunk_id}\n"
            f"text:\n{source.text}\n"
            f"--- END SOURCE {source_id} ---"
        )
    return BuiltContext(text="\n\n".join(sections), sources=tuple(sources))
