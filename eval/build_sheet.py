"""
Build the phase one comparison workbook.

Run with no arguments to get the sheet with questions only, ready for the run.
Pass --results results.json once the run has finished and the same script
fills in our answers, citations and token counts.

    python build_sheet.py
    python build_sheet.py --results results.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

NAVY = "17365D"
TINT = "F2F6FA"
LINE = "D6DCE4"
YELLOW = "FFF2CC"

FONT = "Arial"

HEADERS = [
    ("ID", 7),
    ("Question", 42),
    ("Phase one reference answer", 52),
    ("Our answer", 58),
    ("Our citations", 34),
    ("Declined", 10),
    ("Correct?", 11),
    ("Reviewer note", 30),
    ("Tokens in", 10),
    ("Tokens out", 10),
    ("Time (ms)", 10),
]


def style_header(ws, row: int = 1) -> None:
    for col, (name, width) in enumerate(HEADERS, start=1):
        c = ws.cell(row=row, column=col, value=name)
        c.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[row].height = 28


def thin_border() -> Border:
    side = Side(style="thin", color=LINE)
    return Border(left=side, right=side, top=side, bottom=side)


def build(questions: list[dict], results: dict | None, out: Path) -> None:
    by_id = {}
    if results:
        by_id = {r["id"]: r for r in results.get("results", [])}

    wb = Workbook()

    # ---------- Comparison ----------
    ws = wb.active
    ws.title = "Comparison"
    style_header(ws)
    ws.freeze_panes = "B2"

    border = thin_border()
    body = Font(name=FONT, size=10)
    top_wrap = Alignment(vertical="top", wrap_text=True)

    for i, case in enumerate(questions):
        row = i + 2
        r = by_id.get(case["id"], {})

        citations = ""
        if r.get("citations"):
            parts = []
            for c in r["citations"]:
                label = c.get("standard") or ""
                if c.get("clause"):
                    label += f" {c['clause']}"
                if c.get("pages"):
                    label += f" (p{c['pages']})"
                parts.append(label.strip())
            citations = "\n".join(parts)

        declined = ""
        if r:
            declined = "Yes" if r.get("declined") else "No"
            if r.get("error"):
                declined = "Error"

        values = [
            case["id"],
            case["question"],
            case.get("reference_answer", ""),
            r.get("error") or r.get("our_answer", ""),
            citations,
            declined,
            "",  # Correct? left for the reviewer
            "",  # Reviewer note
            r.get("input_tokens", "") if r else "",
            r.get("output_tokens", "") if r else "",
            r.get("elapsed_ms", "") if r else "",
        ]

        for col, value in enumerate(values, start=1):
            c = ws.cell(row=row, column=col, value=value)
            c.font = body
            c.alignment = top_wrap
            c.border = border
            if i % 2:
                c.fill = PatternFill("solid", fgColor=TINT)
            # The two reviewer columns are the ones to fill in.
            if col in (7, 8):
                c.fill = PatternFill("solid", fgColor=YELLOW)

        ws.row_dimensions[row].height = 82

    last = len(questions) + 1
    dv = DataValidation(
        type="list", formula1='"Correct,Partly,Wrong,Declined fairly"', allow_blank=True
    )
    ws.add_data_validation(dv)
    dv.add(f"G2:G{last}")

    ws.auto_filter.ref = f"A1:K{last}"

    # ---------- Summary ----------
    s = wb.create_sheet("Summary")
    s.column_dimensions["A"].width = 38
    s.column_dimensions["B"].width = 20

    s["A1"] = "Phase one question set against the current pipeline"
    s["A1"].font = Font(name=FONT, size=13, bold=True, color=NAVY)

    meta = [
        ("Questions", len(questions)),
        ("Source", "backend/chat_response_evaluation.py, phase one"),
        ("Provider", (results or {}).get("provider", "not run yet")),
        ("Model", (results or {}).get("model", "not run yet")),
        ("Results per question", (results or {}).get("top_k", "")),
        ("Index chunks", ((results or {}).get("manifest") or {}).get("chunk_count", "")),
        ("Embedding model", ((results or {}).get("manifest") or {}).get("embedding_model", "")),
        ("Document version", ((results or {}).get("manifest") or {}).get("document_version", "")),
    ]
    row = 3
    for label, value in meta:
        s.cell(row=row, column=1, value=label).font = Font(name=FONT, size=10, bold=True)
        s.cell(row=row, column=2, value=value).font = Font(name=FONT, size=10)
        row += 1

    row += 1
    s.cell(row=row, column=1, value="Counts").font = Font(
        name=FONT, size=11, bold=True, color=NAVY
    )
    row += 1
    counts = [
        ("Answered", f'=COUNTIF(Comparison!F2:F{last},"No")'),
        ("Declined", f'=COUNTIF(Comparison!F2:F{last},"Yes")'),
        ("Errors", f'=COUNTIF(Comparison!F2:F{last},"Error")'),
        ("Marked correct", f'=COUNTIF(Comparison!G2:G{last},"Correct")'),
        ("Marked partly", f'=COUNTIF(Comparison!G2:G{last},"Partly")'),
        ("Marked wrong", f'=COUNTIF(Comparison!G2:G{last},"Wrong")'),
        ("Still unreviewed", f'=COUNTBLANK(Comparison!G2:G{last})'),
        ("Total tokens in", f"=SUM(Comparison!I2:I{last})"),
        ("Total tokens out", f"=SUM(Comparison!J2:J{last})"),
        ("Average time (ms)", f'=IFERROR(AVERAGE(Comparison!K2:K{last}),"")'),
    ]
    for label, formula in counts:
        s.cell(row=row, column=1, value=label).font = Font(name=FONT, size=10)
        c = s.cell(row=row, column=2, value=formula)
        c.font = Font(name=FONT, size=10)
        row += 1

    row += 1
    s.cell(row=row, column=1, value="How to use this").font = Font(
        name=FONT, size=11, bold=True, color=NAVY
    )
    row += 1
    notes = [
        "The two shaded columns on Comparison are the ones to fill in: Correct? and Reviewer note.",
        "Correct? has a dropdown: Correct, Partly, Wrong, Declined fairly.",
        "Declined fairly means the regulation genuinely does not cover it, so declining was right.",
        "Everything else on that tab is recorded output and should not be edited.",
        "The phase one reference answers are phase one's own wording. They have not been",
        "verified against the source document, so treat them as a prompt for judgement,",
        "not as a correct answer.",
    ]
    for note in notes:
        s.cell(row=row, column=1, value=note).font = Font(name=FONT, size=10)
        row += 1

    wb.save(out)
    print(f"Written {out}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", type=Path, default=Path("questions.json"))
    ap.add_argument("--results", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=Path("phase1-eval.xlsx"))
    args = ap.parse_args()

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    results = None
    if args.results and args.results.exists():
        results = json.loads(args.results.read_text(encoding="utf-8"))

    build(questions, results, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
