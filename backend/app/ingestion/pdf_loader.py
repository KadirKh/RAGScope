from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

PDF_SIGNATURE = b"%PDF"


@dataclass(frozen=True)
class ExtractedPage:
    document_id: str
    filename: str
    page_number: int
    text: str


def load_pdf(path: str | Path, document_id: str | None = None) -> list[ExtractedPage]:
    """Extract text from each PDF page. Page numbers are 1-based."""
    pdf_path = Path(path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError(f"Expected a .pdf file, got: {pdf_path.name}")

    resolved_document_id = document_id or pdf_path.stem
    filename = pdf_path.name

    try:
        pdf_bytes = pdf_path.read_bytes()
        if not pdf_bytes.startswith(PDF_SIGNATURE):
            raise ValueError("invalid PDF signature")
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Could not read PDF '{pdf_path.name}': {exc}") from exc

    try:
        pages: list[ExtractedPage] = []
        for page in document:
            pages.append(
                ExtractedPage(
                    document_id=resolved_document_id,
                    filename=filename,
                    page_number=page.number + 1,
                    text=page.get_text() or "",
                )
            )
        return pages
    finally:
        document.close()
