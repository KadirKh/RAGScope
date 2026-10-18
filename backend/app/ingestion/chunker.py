from __future__ import annotations

from dataclasses import dataclass

from app.ingestion.pdf_loader import ExtractedPage

DEFAULT_CHUNK_SIZE = 1000
DEFAULT_OVERLAP = 150


@dataclass(frozen=True)
class TextChunk:
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    text: str


def chunk_pages(
    pages: list[ExtractedPage],
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> list[TextChunk]:
    """Split each page into character windows. Chunks never cross page boundaries."""
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be a positive integer, got {chunk_size}")
    if overlap < 0:
        raise ValueError(f"overlap must be >= 0, got {overlap}")
    if overlap >= chunk_size:
        raise ValueError(
            f"overlap ({overlap}) must be smaller than chunk_size ({chunk_size})"
        )

    step = chunk_size - overlap
    chunks: list[TextChunk] = []

    for page in pages:
        text = page.text or ""
        if not text.strip():
            continue

        start = 0
        index = 0
        text_length = len(text)
        while start < text_length:
            end = min(start + chunk_size, text_length)
            chunk_text = text[start:end]
            chunks.append(
                TextChunk(
                    document_id=page.document_id,
                    filename=page.filename,
                    page_number=page.page_number,
                    chunk_id=f"{page.document_id}-p{page.page_number}-c{index}",
                    text=chunk_text,
                )
            )
            if end == text_length:
                break
            start += step
            index += 1

    return chunks
