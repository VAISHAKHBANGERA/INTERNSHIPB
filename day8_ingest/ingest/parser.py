from dataclasses import dataclass
from pathlib import Path
import pymupdf


@dataclass
class ParsedPage:
    source: str
    page: int
    text: str
    table_count: int


def _table_to_markdown(rows: list[list[str | None]]) -> str:
    """Convert PyMuPDF extracted table rows into clean Markdown format."""
    cleaned = [
        [(cell or "").replace("\n", " ").strip() for cell in row]
        for row in rows
        if any(cell and cell.strip() for cell in row)
    ]
    if not cleaned:
        return ""
    header = cleaned[0]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * len(header)) + " |",
    ]
    for row in cleaned[1:]:
        padded = row + [""] * max(0, len(header) - len(row))
        lines.append("| " + " | ".join(padded[: len(header)]) + " |")
    return "\n".join(lines)


def parse_pdf(pdf_path: Path) -> list[ParsedPage]:
    """Extract reading-order text and Markdown tables from every page of a PDF."""
    pages: list[ParsedPage] = []
    with pymupdf.open(pdf_path) as doc:
        for page_idx, page in enumerate(doc, start=1):
            table_finder = page.find_tables()
            found_tables = table_finder.tables if table_finder else []
            table_rects = [pymupdf.Rect(t.bbox) for t in found_tables]

            # Store (y_position, content) so paragraphs and tables keep reading order
            elements: list[tuple[float, str]] = []

            for block in page.get_text("blocks"):
                x0, y0, x1, y1, text, _, block_type = block
                if block_type != 0 or not text.strip():
                    continue
                block_rect = pymupdf.Rect(x0, y0, x1, y1)
                if any(block_rect.intersects(tr) for tr in table_rects):
                    continue  # Avoid duplicating messy raw text that belongs to a table
                elements.append((y0, text.strip()))

            for tab in found_tables:
                md_table = _table_to_markdown(tab.extract())
                if md_table:
                    elements.append((tab.bbox[1], md_table))

            elements.sort(key=lambda item: item[0])
            combined_text = "\n\n".join(content for _, content in elements)

            pages.append(
                ParsedPage(
                    source=pdf_path.name,
                    page=page_idx,
                    text=combined_text,
                    table_count=len(found_tables),
                )
            )
    return pages


def inspect_pdfs(pdf_dir: Path) -> None:
    """Step 1 helper: print page counts, table counts, and text previews."""
    pdf_files = sorted(pdf_dir.glob("*.pdf"))
    if not pdf_files:
        print(f"No PDFs found in {pdf_dir}")
        return
    for pdf_path in pdf_files:
        pages = parse_pdf(pdf_path)
        total_tables = sum(p.table_count for p in pages)
        print(f"\n=== {pdf_path.name} ({len(pages)} pages, {total_tables} tables) ===")
        for p in pages:
            preview = p.text[:220].replace("\n", " ")
            print(f"  Page {p.page} (tables={p.table_count}, chars={len(p.text)}): {preview}...")