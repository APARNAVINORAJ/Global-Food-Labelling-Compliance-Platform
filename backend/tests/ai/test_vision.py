"""Tests for app.services.ai.vision: image resize/reencode logic and
BedrockVision construction. None of these tests contact AWS."""
import io

import pytest
from PIL import Image

from app.services.ai import vision as vision_module
from app.services.ai.vision import (
    MAX_EDGE_PX,
    BedrockVision,
    _converse_image_format,
    resize_image_for_upload,
)
from app.services.integration_errors import IntegrationModelUnavailableError

DUMMY_REGION = "us-east-1"


def make_jpeg(width: int, height: int) -> bytes:
    img = Image.new("RGB", (width, height), color=(200, 30, 30))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def make_png(width: int, height: int, transparent: bool) -> bytes:
    mode = "RGBA" if transparent else "RGB"
    color = (0, 0, 0, 0) if transparent else (10, 200, 10)
    img = Image.new(mode, (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_large_image_is_downscaled_preserving_aspect_ratio():
    original = make_jpeg(3000, 2000)
    out_bytes, out_type, info = resize_image_for_upload(original, "image/jpeg")
    assert out_type == "image/jpeg"
    assert max(info.output_size) == MAX_EDGE_PX
    # 3000x2000 -> longest edge 1500 -> other edge scales to 1000
    assert info.output_size == (1500, 1000)
    assert info.output_bytes < info.original_bytes
    out_img = Image.open(io.BytesIO(out_bytes))
    assert out_img.size == (1500, 1000)


def test_small_image_is_never_upscaled():
    original = make_jpeg(400, 300)
    _, _, info = resize_image_for_upload(original, "image/jpeg")
    assert info.output_size == (400, 300)


def test_image_at_exactly_the_limit_is_unchanged_in_size():
    original = make_jpeg(1500, 900)
    _, _, info = resize_image_for_upload(original, "image/jpeg")
    assert info.output_size == (1500, 900)


def test_opaque_png_is_reencoded_as_jpeg():
    original = make_png(2000, 1000, transparent=False)
    out_bytes, out_type, info = resize_image_for_upload(original, "image/png")
    assert out_type == "image/jpeg"
    assert info.output_media_type == "image/jpeg"
    Image.open(io.BytesIO(out_bytes)).load()  # decodes cleanly


def test_transparent_png_stays_png():
    original = make_png(2000, 1000, transparent=True)
    out_bytes, out_type, info = resize_image_for_upload(original, "image/png")
    assert out_type == "image/png"
    out_img = Image.open(io.BytesIO(out_bytes))
    assert out_img.mode in ("RGBA", "LA", "P")


def test_undecodable_bytes_pass_through_unchanged():
    junk = b"not an image"
    out_bytes, out_type, info = resize_image_for_upload(junk, "image/jpeg")
    assert out_bytes == junk
    assert out_type == "image/jpeg"
    assert info.output_bytes == len(junk)


def test_converse_image_format_strips_mime_prefix():
    assert _converse_image_format("image/jpeg") == "jpeg"
    assert _converse_image_format("image/png") == "png"
    assert _converse_image_format("image/webp") == "webp"


# ---------- BedrockVision construction ----------
#
# app.core.config reads BEDROCK_VISION_MODEL_ID once at import time (a class
# attribute, not a function-time read), so these tests patch the getter
# vision.py imported rather than the environment, which would arrive too
# late.

def test_missing_bedrock_vision_model_is_rejected_clearly(monkeypatch):
    monkeypatch.setattr(vision_module, "get_bedrock_vision_model_id", lambda: "")
    monkeypatch.setattr(vision_module, "get_aws_region", lambda: DUMMY_REGION)

    with pytest.raises(IntegrationModelUnavailableError) as excinfo:
        BedrockVision()
    assert "BEDROCK_VISION_MODEL_ID" in str(excinfo.value)


def test_explicit_model_argument_overrides_config(monkeypatch):
    monkeypatch.setattr(vision_module, "get_bedrock_vision_model_id", lambda: "config-model-should-be-ignored")
    monkeypatch.setattr(vision_module, "get_aws_region", lambda: DUMMY_REGION)

    instance = BedrockVision(model="explicit-model-id")
    assert instance.model == "explicit-model-id"


def test_model_and_region_come_from_config_by_default(monkeypatch):
    monkeypatch.setattr(vision_module, "get_bedrock_vision_model_id", lambda: "amazon.nova-lite-v1:0")
    monkeypatch.setattr(vision_module, "get_aws_region", lambda: DUMMY_REGION)

    instance = BedrockVision()
    assert instance.model == "amazon.nova-lite-v1:0"
    assert instance.region == DUMMY_REGION
