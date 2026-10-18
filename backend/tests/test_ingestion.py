from pathlib import Path

import pymupdf
import pytest

from app.ingestion.chunker import chunk_pages
from app.ingestion.pdf_loader import ExtractedPage, load_pdf


def _write_pdf(path: Path, page_texts: list[str]) -> Path:
    document = pymupdf.open()
    for text in page_texts:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    document.save(path)
    document.close()
    return path


def test_load_pdf_extracts_multiple_pages_with_one_based_numbers(tmp_path: Path) -> None:
    pdf_path = _write_pdf(
        tmp_path / "sample.pdf",
        ["First page text", "Second page text"],
    )

    pages = load_pdf(pdf_path)

    assert len(pages) == 2
    assert [page.page_number for page in pages] == [1, 2]
    assert "First page text" in pages[0].text
    assert "Second page text" in pages[1].text
    assert pages[0].filename == "sample.pdf"
    assert pages[0].document_id == "sample"
    assert pages[1].document_id == "sample"


def test_load_pdf_preserves_custom_document_id(tmp_path: Path) -> None:
    pdf_path = _write_pdf(tmp_path / "notes.pdf", ["Hello"])

    pages = load_pdf(pdf_path, document_id="doc-42")

    assert pages[0].document_id == "doc-42"
    assert pages[0].filename == "notes.pdf"


def test_empty_page_is_extracted_but_not_chunked(tmp_path: Path) -> None:
    pdf_path = _write_pdf(
        tmp_path / "mixed.pdf",
        ["Visible text", ""],
    )

    pages = load_pdf(pdf_path)
    chunks = chunk_pages(pages, chunk_size=100, overlap=10)

    assert len(pages) == 2
    assert pages[1].page_number == 2
    assert pages[1].text.strip() == ""
    assert all(chunk.page_number == 1 for chunk in chunks)
    assert not any(chunk.page_number == 2 for chunk in chunks)


def test_chunking_uses_character_windows_and_overlap() -> None:
    text = "abcdefghijklmnopqrstuvwxyz" * 10  # 260 characters
    pages = [
        ExtractedPage(
            document_id="doc",
            filename="doc.pdf",
            page_number=1,
            text=text,
        )
    ]

    chunks = chunk_pages(pages, chunk_size=50, overlap=10)

    assert all(len(chunk.text) <= 50 for chunk in chunks)
    assert "".join(chunk.text[:40] for chunk in chunks[:-1]) + chunks[-1].text == text
    assert chunks[0].text[40:] == chunks[1].text[:10]
    assert chunks[0].chunk_id == "doc-p1-c0"
    assert chunks[1].chunk_id == "doc-p1-c1"


def test_chunks_preserve_metadata_and_do_not_merge_pages() -> None:
    pages = [
        ExtractedPage(
            document_id="paper",
            filename="paper.pdf",
            page_number=1,
            text="A" * 20,
        ),
        ExtractedPage(
            document_id="paper",
            filename="paper.pdf",
            page_number=2,
            text="B" * 20,
        ),
    ]

    chunks = chunk_pages(pages, chunk_size=15, overlap=5)

    assert chunks
    assert all(chunk.document_id == "paper" for chunk in chunks)
    assert all(chunk.filename == "paper.pdf" for chunk in chunks)
    page_one = [chunk for chunk in chunks if chunk.page_number == 1]
    page_two = [chunk for chunk in chunks if chunk.page_number == 2]
    assert page_one
    assert page_two
    assert all(set(chunk.text) == {"A"} for chunk in page_one)
    assert all(set(chunk.text) == {"B"} for chunk in page_two)


def test_load_pdf_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "missing.pdf"
    with pytest.raises(FileNotFoundError, match="PDF not found"):
        load_pdf(missing)


def test_load_pdf_rejects_non_pdf_extension(tmp_path: Path) -> None:
    text_path = tmp_path / "notes.txt"
    text_path.write_text("not a pdf", encoding="utf-8")

    with pytest.raises(ValueError, match="Expected a .pdf file"):
        load_pdf(text_path)


def test_load_pdf_rejects_unreadable_pdf(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"this is not a valid pdf")

    with pytest.raises(ValueError, match="Could not read PDF"):
        load_pdf(bad_pdf)


@pytest.mark.parametrize(
    ("chunk_size", "overlap"),
    [(0, 0), (-1, 0), (100, -1), (100, 100), (100, 150)],
)
def test_chunk_pages_rejects_invalid_sizes(chunk_size: int, overlap: int) -> None:
    pages = [
        ExtractedPage(
            document_id="doc",
            filename="doc.pdf",
            page_number=1,
            text="hello",
        )
    ]
    with pytest.raises(ValueError):
        chunk_pages(pages, chunk_size=chunk_size, overlap=overlap)
