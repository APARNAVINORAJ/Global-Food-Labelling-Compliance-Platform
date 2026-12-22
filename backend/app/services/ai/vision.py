"""
Image model access, behind an interface. Mirrors llm.py: one Protocol, one
Bedrock implementation, shared Converse plumbing from bedrock.py.

A vision model is used for transcription only. It reads the printed text off
a label photograph. It never judges compliance, and nothing in this module or
its callers asks it to.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Protocol

from PIL import Image

from app.core.config import get_aws_region, get_bedrock_vision_model_id
from app.services.integration_errors import IntegrationModelUnavailableError

from .bedrock import Completion, bedrock_runtime_client, completion_from_converse, converse

__all__ = ["Completion", "Vision", "BedrockVision", "resize_image_for_upload", "ResizeInfo"]

# A label photo does not need to arrive at camera resolution: the label text
# is legible in a 1500px image, and every extra pixel is extra input tokens
# for no gain in what gets transcribed.
MAX_EDGE_PX = 1500
JPEG_QUALITY = 85


@dataclass
class ResizeInfo:
    """What resize_image_for_upload actually did, for callers that want to
    report the effect rather than assume it."""
    original_size: tuple[int, int]
    original_bytes: int
    output_size: tuple[int, int]
    output_bytes: int
    output_media_type: str


def resize_image_for_upload(
    image_bytes: bytes, media_type: str, max_edge: int = MAX_EDGE_PX
) -> tuple[bytes, str, ResizeInfo]:
    """Downscale so the longest edge is at most `max_edge` pixels, preserving
    aspect ratio, and never upscale a smaller image.

    Re-encoded as JPEG at quality 85, except a PNG with an alpha channel that
    actually uses transparency, which stays PNG so the transparency is not
    silently flattened onto black. Anything that fails to decode (a format
    Pillow does not recognise) is sent through unchanged rather than dropped,
    since a slower upload beats a failed one.
    """
    original_bytes = len(image_bytes)
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception:
        info = ResizeInfo(
            original_size=(0, 0),
            original_bytes=original_bytes,
            output_size=(0, 0),
            output_bytes=original_bytes,
            output_media_type=media_type,
        )
        return image_bytes, media_type, info

    original_size = img.size
    width, height = original_size
    longest = max(width, height)

    if longest > max_edge:
        scale = max_edge / longest
        new_size = (max(1, round(width * scale)), max(1, round(height * scale)))
        img = img.resize(new_size, Image.LANCZOS)
    else:
        new_size = original_size

    has_transparency = img.mode in ("RGBA", "LA") or (
        img.mode == "P" and "transparency" in img.info
    )
    keep_png = media_type == "image/png" and has_transparency

    buf = io.BytesIO()
    if keep_png:
        img.save(buf, format="PNG", optimize=True)
        output_media_type = "image/png"
    else:
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.save(buf, format="JPEG", quality=JPEG_QUALITY)
        output_media_type = "image/jpeg"

    output_bytes = buf.getvalue()
    info = ResizeInfo(
        original_size=original_size,
        original_bytes=original_bytes,
        output_size=new_size,
        output_bytes=len(output_bytes),
        output_media_type=output_media_type,
    )
    return output_bytes, output_media_type, info


class Vision(Protocol):
    def read_image(self, image_bytes: bytes, media_type: str,
                    prompt: str, max_tokens: int = 600) -> Completion: ...


def _converse_image_format(media_type: str) -> str:
    """Converse wants the bare format name ("jpeg", "png", "webp"), not a
    MIME type. resize_image_for_upload only ever hands back one of the
    three this module deals in, so the mapping is just dropping the prefix.
    """
    return media_type.split("/", 1)[-1]


class BedrockVision:
    """Amazon Bedrock, Converse API only, same scope note as BedrockLLM:
    no Knowledge Bases, no managed chunking, just a Vision implementation.

    Shares its client construction and error translation with BedrockLLM
    (bedrock_runtime_client / converse in bedrock.py), so a bad or disabled
    model id, or missing credentials, produce the same message whether it is
    the text or the vision path that hit it.
    """

    def __init__(self, model: str | None = None, region: str | None = None) -> None:
        self.model = model or get_bedrock_vision_model_id()
        if not self.model:
            raise IntegrationModelUnavailableError(
                "BEDROCK_VISION_MODEL_ID is not configured. Bedrock model ids "
                "are region specific: list what is enabled in your account "
                "with boto3's bedrock.list_foundation_models(), or check "
                "Bedrock > Model access in the console, then set "
                "BEDROCK_VISION_MODEL_ID to an image-capable id returned there."
            )
        self.region = region or get_aws_region()
        self.client = bedrock_runtime_client(self.region)

    def read_image(self, image_bytes: bytes, media_type: str,
                    prompt: str, max_tokens: int = 600) -> Completion:
        image_bytes, media_type, _ = resize_image_for_upload(image_bytes, media_type)
        image_format = _converse_image_format(media_type)

        response = converse(
            self.client, self.model, self.region,
            content=[
                {"text": prompt},
                {"image": {"format": image_format, "source": {"bytes": image_bytes}}},
            ],
            max_tokens=max_tokens,
        )
        return completion_from_converse(response, self.model)
