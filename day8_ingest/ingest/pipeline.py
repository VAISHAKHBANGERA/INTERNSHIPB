import argparse
from pathlib import Path

from day8_ingest.ingest.chunker import Chunk, chunk_by_heading, chunk_fixed
from day8_ingest.ingest.parser import inspect_pdfs, parse_pdf
from day8_ingest.ingest.store import store_chunks

DEFAULT_PDF_DIR = Path(__file__).resolve().parent.parent / "pdfs"


def ingest_directory(
    pdf_dir: Path,
    strategy: str,
    chunk_size: int = 500,
    overlap: int = 100,
) -> list[Chunk]:
    pdf_files = sorted(pdf_dir.glob("*.pdf"))
    if not pdf_files:
        raise FileNotFoundError(f"No PDF files found in {pdf_dir}")

    all_chunks: list[Chunk] = []
    for pdf_path in pdf_files:
        pages = parse_pdf(pdf_path)
        if strategy == "fixed":
            chunks = chunk_fixed(pages, chunk_size=chunk_size, overlap=overlap)
        elif strategy == "heading":
            chunks = chunk_by_heading(pages)
        else:
            raise ValueError(f"Unknown strategy: {strategy}")

        print(f"  {pdf_path.name}: {len(pages)} pages -> {len(chunks)} chunks ({strategy})")
        all_chunks.extend(chunks)

    store_chunks(all_chunks, strategy=strategy)
    return all_chunks


def main() -> None:
    parser = argparse.ArgumentParser(description="PDF Ingestion Pipeline (parse -> chunk -> embed -> store)")
    parser.add_argument("--pdf-dir", type=Path, default=DEFAULT_PDF_DIR, help="Directory of PDF manuals")
    parser.add_argument("--inspect", action="store_true", help="Inspect PDFs (pages, tables, preview) without storing")
    parser.add_argument("--strategy", choices=["fixed", "heading"], default="fixed", help="Chunking strategy")
    parser.add_argument("--chunk-size", type=int, default=500, help="Fixed chunk size in chars (default: 500)")
    parser.add_argument("--overlap", type=int, default=100, help="Fixed overlap in chars (default: 100)")
    args = parser.parse_args()

    if args.inspect:
        inspect_pdfs(args.pdf_dir)
        return

    print(f"Running ingestion: strategy={args.strategy}, pdf_dir={args.pdf_dir}")
    ingest_directory(
        pdf_dir=args.pdf_dir,
        strategy=args.strategy,
        chunk_size=args.chunk_size,
        overlap=args.overlap,
    )


if __name__ == "__main__":
    main()