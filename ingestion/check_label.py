"""
Command line entry point for the label compliance checker, no FastAPI or
frontend needed.

    python check_label.py --file sample_label.json
    python check_label.py --sample     # writes a runnable sample_label.json

sample_label.json holds the ten submitted field values plus a jurisdiction:

    {
        "jurisdiction": "FSANZ",
        "fields": {
            "product_name": "...",
            ...
        }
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
from label_check import FIELDS, check_label
from llm import get_llm
from retriever import Retriever
from store import LocalVectorStore

INDEX_DIR = os.getenv("INDEX_DIR", "index")

SAMPLE = {
    "jurisdiction": "FSANZ",
    "fields": {
        "product_name": "Choc Chip Muesli Bars",
        "business_name_address": "Sunrise Bakery Pty Ltd, 12 Miller Street, Auckland, New Zealand",
        "ingredient_list": "Rolled oats, wheat flour, sugar, chocolate chips (cocoa mass, sugar, cocoa "
                            "butter, soy lecithin), vegetable oil, honey, salt",
        "allergen_declaration": "Contains wheat, soy. May contain traces of peanut and tree nut.",
        "nutrition_information": "Per 100g: Energy 1850kJ, Protein 6.2g, Fat 14.1g, Saturated Fat 5.3g, "
                                  "Carbohydrate 58.4g, Sugars 22.1g, Sodium 180mg",
        "country_of_origin": "Made in New Zealand from at least 70% New Zealand ingredients",
        "storage_instructions": "Store in a cool, dry place. Once opened, consume within 2 weeks.",
        "net_weight_volume": "180g",
        "date_marking": "Best Before 12 03 2027",
        "lot_identification": "LOT 24A118",
    },
}


def write_sample(path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(SAMPLE, f, indent=2)
    print(f"Wrote sample label to {path}")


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
    parser = argparse.ArgumentParser(description="Check a food label against the regulation, field by field.")
    parser.add_argument("--file", default="sample_label.json", help="path to a label JSON file")
    parser.add_argument("--sample", action="store_true", help="write a sample label file to --file and exit")
    parser.add_argument("--k", type=int, default=3, help="passages to retrieve per field")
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
    fields = data.get("fields", {})

    store = LocalVectorStore.load(INDEX_DIR)
    retriever = Retriever(store, Embedder())
    llm = get_llm()

    result = check_label(fields, retriever, llm, jurisdiction, k=args.k)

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
