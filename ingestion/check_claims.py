"""
Command line entry point for the nutrition claims checker, no FastAPI or
frontend needed. Mirrors check_label.py.

    python check_claims.py --file sample_claims.json
    python check_claims.py --sample     # writes a runnable sample_claims.json

sample_claims.json holds the submitted product info, panel and claims:

    {
        "jurisdiction": "FSANZ",
        "product_name": "...",
        "product_type": "...",
        "nutrition_info": "...",
        "claims": ["low_fat", "gluten_free", ...]
    }
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from dotenv import load_dotenv

load_dotenv()

from claims_check import CLAIM_KEYS, check_claims
from embedder import Embedder
from llm import get_llm
from retriever import Retriever
from store import LocalVectorStore

INDEX_DIR = os.getenv("INDEX_DIR", "index")

SAMPLE = {
    "jurisdiction": "FSANZ",
    "product_name": "Choc Chip Muesli Bars",
    "product_type": "Cereal bar",
    "nutrition_info": "Per 100g: Energy 1850kJ, Protein 6.2g, Fat 14.1g, Saturated Fat 5.3g, "
                       "Carbohydrate 58.4g, Sugars 22.1g, Dietary Fibre 7.5g, Sodium 180mg",
    "claims": [
        "low_fat",
        "reduced_fat",
        "good_source_of_protein",
        "high_in_fibre",
        "gluten_free",
    ],
}


def write_sample(path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(SAMPLE, f, indent=2)
    print(f"Wrote sample claims to {path}")


def format_citation(c) -> str:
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
    parser = argparse.ArgumentParser(description="Check nutrition content claims against the regulation.")
    parser.add_argument("--file", default="sample_claims.json", help="path to a claims JSON file")
    parser.add_argument("--sample", action="store_true", help="write a sample claims file to --file and exit")
    parser.add_argument("--k", type=int, default=3, help="passages to retrieve per claim")
    args = parser.parse_args()

    if args.sample:
        write_sample(args.file)
        return

    if not os.path.exists(args.file):
        print(f"No such file: {args.file}. Run with --sample to create one.", file=sys.stderr)
        sys.exit(1)

    with open(args.file, encoding="utf-8") as f:
        data = json.load(f)

    jurisdiction = data.get("jurisdiction", "FSANZ")
    product_name = data.get("product_name", "")
    product_type = data.get("product_type", "")
    nutrition_info = data.get("nutrition_info", "")
    claims = [c for c in data.get("claims", []) if c in CLAIM_KEYS]

    store = LocalVectorStore.load(INDEX_DIR)
    retriever = Retriever(store, Embedder())
    llm = get_llm()

    result = check_claims(
        product_name, product_type, nutrition_info, claims, retriever, llm, jurisdiction, k=args.k
    )

    for check in result.checks:
        print(f"[{check.status}] {check.item}")
        print(f"  {check.message}")
        if check.recommendation:
            print(f"  Recommendation: {check.recommendation}")
        for c in check.citations:
            print(f"  - {format_citation(c)}")
        print()

    print(f"Overall: {result.overall_status}")
    print(result.summary)
    print(f"model: {result.model}, input_tokens: {result.input_tokens}, "
          f"output_tokens: {result.output_tokens}")


if __name__ == "__main__":
    main()
