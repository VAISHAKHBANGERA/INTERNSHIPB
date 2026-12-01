from dataclasses import dataclass
import re
from day8_ingest.ingest.parser import ParsedPage

# Matches numbered section headings like "1. Operating Hours" or "2.1 SLA Matrix"
HEADING_RE = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+[A-Z].{2,90}|SECTION\s+\d+[:.\s].+)$")


@dataclass
class Chunk:
    strategy: str
    source: str
    page: int
    section: str
    chunk_index: int
    content: str
    char_count: int
    word_count: int


def chunk_fixed(
    pages: list[ParsedPage],
    chunk_size: int = 500,
    overlap: int = 100,
) -> list[Chunk]:
    """Strategy A: Fixed-size sliding window (in characters) with overlap per page."""
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    chunks: list[Chunk] = []
    step = chunk_size - overlap
    idx = 0

    for p in pages:
        text = p.text.strip()
        if not text:
            continue
        start = 0
        while start < len(text):
            piece = text[start : start + chunk_size].strip()
            if piece:
                chunks.append(
                    Chunk(
                        strategy="fixed",
                        source=p.source,
                        page=p.page,
                        section="fixed-window",
                        chunk_index=idx,
                        content=piece,
                        char_count=len(piece),
                        word_count=len(piece.split()),
                    )
                )
                idx += 1
            if start + chunk_size >= len(text):
                break
            start += step

    return chunks


def chunk_by_heading(pages: list[ParsedPage]) -> list[Chunk]:
    """Strategy B: Split document on section headings, keeping each topic + table intact."""
    chunks: list[Chunk] = []
    current_section = "Introduction"
    current_page = pages[0].page if pages else 1
    source = pages[0].source if pages else "unknown"
    buffer: list[str] = []
    idx = 0

    def flush() -> None:
        nonlocal idx
        body = "\n\n".join(buffer).strip()
        if not body or len(body) < 40:
            return
        chunks.append(
            Chunk(
                strategy="heading",
                source=source,
                page=current_page,
                section=current_section,
                chunk_index=idx,
                content=body,
                char_count=len(body),
                word_count=len(body.split()),
            )
        )
        idx += 1

    for p in pages:
        for block in p.text.split("\n\n"):
            line = block.strip()
            if not line:
                continue
            first_line = line.splitlines()[0].strip()
            if HEADING_RE.match(first_line):
                flush()
                buffer = [line]
                current_section = first_line
                current_page = p.page
            else:
                if not buffer:
                    current_page = p.page
                buffer.append(line)

    flush()
    return chunks