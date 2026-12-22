"""
Reading the ten label fields off a photograph of a label.

This module transcribes, it does not judge. The vision model is asked for
nothing but the text printed on the label, split into the same ten fields
label_check.py checks. The result is shown to the user for correction, and
the existing grounded label check runs afterwards on whatever the user
confirms.

No compliance verdict is produced here, and none may be added. A verdict from
a model looking at a picture would be ungrounded: it would come from the
model's own knowledge of food regulation rather than from retrieved
regulatory text, which is exactly what answer.py and label_check.py exist to
prevent.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .label_check import FIELD_KEYS, FIELDS
from .vision import Vision

# The reply is ten short "field: value" lines, nowhere near a model's full
# output budget. Capping it keeps a slow or confused response from running on
# and costs nothing when the model behaves.
DEFAULT_MAX_TOKENS = 600

# Sentinel the model is told to return when the photograph cannot be read as a
# label at all. Kept distinct from an empty extraction, which means the label
# was read but a field was not printed on it.
UNREADABLE = "CANNOT_READ_IMAGE"

PROMPT = """You are transcribing the text printed on a photograph of a food label.

Read ONLY what is printed on the label. Do not infer, complete or correct \
anything. Copy the wording as it appears, including its spelling and \
punctuation.

If a field is not shown on the label, return it with an empty value. Never \
guess a value, and never fill a field from your own knowledge of what such a \
product usually says.

Do not judge compliance. Do not say whether the label is correct, complete or \
adequate. Do not comment on the label in any way.

Return one line per field, in this exact form, and nothing else:

field_key: value

A field's printed content is very often more than one line, for example a \
nutrition information panel. Where that happens, still return the field on a \
single line: join its parts with "; ", in the order they are printed, and \
lose nothing. For example, a nutrition panel printed as

    Servings per pack: 33
    Serving size: 30g
                          Per serving   Per 100g
    Energy                 700kJ         2330kJ
    Protein                2.1g          7.0g
    Fat, total             1.4g          4.7g
    Carbohydrate           16.5g         55.0g
    Sugars                 1.2g          4.0g
    Sodium                 45mg          150mg

becomes one line:

nutrition_information: Servings per pack: 33; Serving size: 30g; Energy: Per serving 700kJ, Per 100g 2330kJ; Protein: Per serving 2.1g, Per 100g 7.0g; Fat, total: Per serving 1.4g, Per 100g 4.7g; Carbohydrate: Per serving 16.5g, Per 100g 55.0g; Sugars: Per serving 1.2g, Per 100g 4.0g; Sodium: Per serving 45mg, Per 100g 150mg

Where a panel has more than one column, such as per serving and per 100g, \
keep every column and label each value with its column heading as shown \
above, so no column is silently dropped. The same joining applies to any \
other field whose content spans multiple lines, such as a long ingredient \
list.

The field keys, in order:
{field_lines}

If the image is not a photograph of a label, or the text cannot be made out at \
all, reply with exactly {unreadable} and nothing else."""


class ExtractionError(Exception):
    """The photograph could not be turned into label fields.

    Raised instead of returning a result, so a failed transcription can never
    be mistaken downstream for a compliance outcome.
    """


@dataclass
class ExtractionResult:
    fields: dict[str, str] = field(default_factory=dict)
    model: str = "none"
    input_tokens: int = 0
    output_tokens: int = 0
    elapsed_seconds: float = 0.0


def build_prompt() -> str:
    field_lines = "\n".join(f"{key} ({display})" for key, display in FIELDS)
    return PROMPT.format(field_lines=field_lines, unreadable=UNREADABLE)


def parse_fields(text: str) -> dict[str, str]:
    """Parse "field_key: value" lines into a dict keyed by FIELD_KEYS.

    Every key is present in the result: a field the model omitted comes back
    empty rather than missing, so callers never have to distinguish "not on
    the label" from "not mentioned by the model". Lines naming a key that is
    not one of the ten are ignored. Values may themselves contain colons
    (times, ratios, "Servings per pack: 33" inside a joined nutrition panel),
    so only the first colon on a line is a separator. The prompt asks the
    model to keep a multi-line field (a nutrition panel, a long ingredient
    list) on one line, its parts joined with "; ", so a single "key: value"
    line is enough to carry it here - no multi-line handling needed on this
    side.
    """
    fields = {key: "" for key in FIELD_KEYS}
    known = set(FIELD_KEYS)

    for line in text.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        if key not in known:
            continue
        fields[key] = value.strip()

    return fields


def extract_label(
    image_bytes: bytes,
    media_type: str,
    vision: Vision,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> ExtractionResult:
    started = time.perf_counter()
    result = vision.read_image(image_bytes, media_type, build_prompt(), max_tokens=max_tokens)
    elapsed_seconds = time.perf_counter() - started
    text = (result.text or "").strip()

    if not text:
        raise ExtractionError(
            "The image model returned an empty response. Try a clearer or "
            "closer photograph of the label."
        )

    if UNREADABLE in text:
        raise ExtractionError(
            "The label text could not be made out in this image. Try a "
            "sharper, better lit photograph taken square on to the label."
        )

    fields = parse_fields(text)

    if not any(fields.values()):
        # Either the reply named none of the ten fields, or it named them all
        # with nothing in them. Either way no label text was transcribed, and
        # returning ten blanks would look like a label with nothing on it.
        raise ExtractionError(
            "No label text could be read from this image. Try a sharper, "
            "better lit photograph taken square on to the label."
        )

    return ExtractionResult(
        fields=fields,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        elapsed_seconds=elapsed_seconds,
    )
