"""
Command line entry point for the full pipeline, no FastAPI or frontend needed.

    python ask.py "Can I add potassium sorbate to a fruit juice?"

Explicit load_dotenv() here too: INDEX_DIR is read directly below, and we do
not want that to depend on import order picking it up as a side effect of
importing llm.
"""
from __future__ import annotations

import argparse
import os
import time

from dotenv import load_dotenv

load_dotenv()

from answer import Citation, generate
from embedder import Embedder
from llm import get_llm
from retriever import Retriever, rewrite_query
from store import LocalVectorStore

INDEX_DIR = os.getenv("INDEX_DIR", "index")


def format_citation(c: Citation) -> str:
    """Same readable form as Chunk.citation() in store.py."""
    parts = [c.standard]
    if c.clause:
        parts.append(f"section {c.clause}")
    if c.page_start == c.page_end:
        parts.append(f"page {c.page_start}")
    else:
        parts.append(f"pages {c.page_start}-{c.page_end}")
    line = ", ".join(parts)
    if c.section_title:
        line += f' "{c.section_title}"'
    return line


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the regulatory compliance assistant a question.")
    parser.add_argument("question")
    parser.add_argument("--k", type=int, default=5, help="top_k passages to retrieve")
    parser.add_argument("--jurisdiction", default="FSANZ")
    parser.add_argument("--raw", action="store_true", help="print the model's raw reply before parsing")
    parser.add_argument("--expand", action="store_true",
                         help="follow cross references in the hits (Standard/Schedule/clause), off by default")
    parser.add_argument("--rewrite", action="store_true",
                         help="ask the LLM for alternative phrasings and merge with RRF, off by default")
    args = parser.parse_args()

    store = LocalVectorStore.load(INDEX_DIR)
    retriever = Retriever(store, Embedder())
    llm = get_llm()

    if args.rewrite:
        questions = rewrite_query(args.question, llm)
        hits = retriever.search_multi(questions, jurisdiction=args.jurisdiction, k=args.k)
        if args.expand:
            hits = retriever.expand_references(args.question, hits)
    elif args.expand:
        hits = retriever.search_with_references(args.question, jurisdiction=args.jurisdiction, k=args.k)
    else:
        hits = retriever.search(args.question, jurisdiction=args.jurisdiction, k=args.k)

    if args.raw:
        raw = llm.complete
        def traced(prompt: str, _complete=raw):
            completion = _complete(prompt)
            print("--- raw reply ---")
            print(completion.text)
            print("--- end raw reply ---\n")
            return completion
        llm.complete = traced

    started = time.perf_counter()
    result = generate(args.question, hits, llm, args.jurisdiction)
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    print(result.answer)
    print()
    for c in result.citations:
        print(format_citation(c))
    print()
    print(f"insufficient_evidence: {result.insufficient_evidence}")
    print(f"model: {result.model}, input_tokens: {result.input_tokens}, "
          f"output_tokens: {result.output_tokens}, elapsed_ms: {elapsed_ms}")


if __name__ == "__main__":
    main()
