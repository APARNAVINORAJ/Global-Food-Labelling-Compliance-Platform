"""
Command line entry point for the ingredient list checker, no FastAPI or
frontend needed. Mirrors check_label.py.

    python check_ingredients.py --file sample_ingredients.json
    python check_ingredients.py --sample     # writes a runnable sample_ingredients.json

sample_ingredients.json holds the submitted ingredient list, jurisdiction and
the two optional inputs (product_name, allergen_declaration):

    {
        "jurisdiction": "FSANZ",
        "ingredient_list": "...",
        "product_name": "...",
        "allergen_declaration": "..."
    }
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from dotenv import load_dotenv

load_dotenv()

from embedder import Embedder
from ingredient_check import check_ingredients
from llm import get_llm
from retriever import Retriever
from store import LocalVectorStore

INDEX_DIR = os.getenv("INDEX_DIR", "index")

SAMPLE = {
    "jurisdiction": "FSANZ",
    "product_name": "Choc Chip Muesli Bars",
    "ingredient_list": (
        "Rolled oats, wheat flour, sugar, chocolate chips (cocoa mass, sugar, cocoa "
        "butter, soy lecithin), vegetable oil, honey, salt, potassium sorbate (E202), "
        "natural flavor"
    ),
    "allergen_declaration": "Contains wheat, soy. May contain traces of peanut and tree nut.",
}


def write_sample(path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(SAMPLE, f, indent=2)
    print(f"Wrote sample ingredient list to {path}")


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
    parser = argparse.ArgumentParser(description="Check an ingredient list against the regulation.")
    parser.add_argument("--file", default="sample_ingredients.json", help="path to an ingredients JSON file")
    parser.add_argument("--sample", action="store_true", help="write a sample ingredients file to --file and exit")
    parser.add_argument("--k", type=int, default=3, help="passages to retrieve per check")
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
    ingredient_list = data.get("ingredient_list", "")
    product_name = data.get("product_name", "")
    allergen_declaration = data.get("allergen_declaration", "")

    store = LocalVectorStore.load(INDEX_DIR)
    retriever = Retriever(store, Embedder())
    llm = get_llm()

    result = check_ingredients(
        ingredient_list,
        retriever,
        llm,
        jurisdiction,
        product_name=product_name,
        allergen_declaration=allergen_declaration,
        k=args.k,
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
