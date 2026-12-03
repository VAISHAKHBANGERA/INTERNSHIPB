import re
from rank_bm25 import BM25Okapi
from day9_retrieval.ingest_multilingual import CHUNKS


def tokenize(text: str) -> list[str]:
    """Keep Tamil words and hyphenated model/error codes (e.g., pb-980, err-bat-09) intact."""
    tokens = re.findall(r"[\u0B80-\u0BFF]+|[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())
    expanded: list[str] = []
    for tok in tokens:
        expanded.append(tok)
        if "-" in tok:
            expanded.extend(tok.split("-"))
    return expanded


def main() -> None:
    corpus_tokens = [tokenize(f"{c['section']} {c['content']}") for c in CHUNKS]
    bm25 = BM25Okapi(corpus_tokens)

    for query in ["ERR-BAT-09 ZOLL-R3", "TUTT-3870 E-14", "BBR-400 temperature"]:
        scores = bm25.get_scores(tokenize(query))
        top3 = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)[:3]
        print(f"\nBM25 Query: {query}")
        for rank, (idx, score) in enumerate(top3, start=1):
            c = CHUNKS[idx]
            print(f"  {rank}. [score={score:.2f}] {c['source']} p.{c['page']} | {c['section']}")


if __name__ == "__main__":
    main()
