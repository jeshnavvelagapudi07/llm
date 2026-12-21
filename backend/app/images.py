from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import threading
from dataclasses import dataclass
from typing import Protocol

import httpx
from PIL import Image

from .config import Settings

ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "1:1": (512, 512),
    "16:9": (768, 432),
    "9:16": (432, 768),
    "4:3": (640, 480),
    "3:4": (480, 640),
}


class ImageError(RuntimeError):
    pass


@dataclass
class GeneratedImage:
    data: bytes
    width: int
    height: int


class ImageService(Protocol):
    async def generate(self, prompt: str, aspect_ratio: str = "1:1", steps: int | None = None) -> GeneratedImage: ...


def _dimensions(aspect_ratio: str, max_side: int) -> tuple[int, int]:
    width, height = ASPECT_DIMENSIONS.get(aspect_ratio, ASPECT_DIMENSIONS["1:1"])
    longest = max(width, height)
    if longest > max_side:
        scale = max_side / longest
        width = max(256, int(width * scale) // 8 * 8)
        height = max(256, int(height * scale) // 8 * 8)
    return width, height


class LocalDiffusersImageService:
    def __init__(self, settings: Settings):
        self.model_id = settings.image_model_id
        self.default_steps = settings.image_steps
        self.max_side = settings.image_max_side
        self._pipeline = None
        self._device = "cpu"
        self._lock = threading.Lock()

    def _load_pipeline(self):
        with self._lock:
            if self._pipeline is not None:
                return self._pipeline
            try:
                import torch
                from diffusers import AutoPipelineForText2Image
            except ImportError as exc:
                raise ImageError(
                    "Local image generation needs PyTorch and diffusers. "
                    "Install backend/requirements-image.txt or set IMAGE_BACKEND=remote."
                ) from exc

            torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
            cuda = torch.cuda.is_available()
            self._device = "cuda" if cuda else "cpu"
            kwargs: dict = {}
            # CPU uses bf16: half the memory of fp32 and no unsupported fp16 CPU ops.
            kwargs["torch_dtype"] = torch.float16 if cuda else torch.bfloat16
            pipeline = None
            last_error: Exception | None = None
            # Prefer weights already in the local cache, then download only if missing.
            attempts = (
                {"variant": "fp16", "local_files_only": True},
                {"local_files_only": True},
                {"variant": "fp16"},
                {},
            )
            for extra in attempts:
                try:
                    pipeline = AutoPipelineForText2Image.from_pretrained(self.model_id, **extra, **kwargs)
                    break
                except Exception as exc:
                    last_error = exc
            if pipeline is None:
                raise ImageError(f"Could not load image model {self.model_id}: {last_error}") from last_error
            pipeline = pipeline.to(self._device)
            if hasattr(pipeline, "enable_attention_slicing"):
                pipeline.enable_attention_slicing()
            if hasattr(pipeline, "set_progress_bar_config"):
                pipeline.set_progress_bar_config(disable=True)
            self._pipeline = pipeline
            return pipeline

    def _generate_sync(self, prompt: str, width: int, height: int, steps: int) -> GeneratedImage:
        import torch

        pipeline = self._load_pipeline()
        generator = torch.Generator(device=self._device).manual_seed(int.from_bytes(os.urandom(4), "big") % (2**31))
        is_turbo = "turbo" in self.model_id.lower() or "lightning" in self.model_id.lower()
        guidance = 0.0 if is_turbo else 7.0
        with torch.inference_mode():
            result = pipeline(
                prompt=prompt,
                num_inference_steps=steps,
                guidance_scale=guidance,
                width=width,
                height=height,
                generator=generator,
            )
        image = result.images[0].convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return GeneratedImage(data=buffer.getvalue(), width=image.width, height=image.height)

    async def generate(self, prompt: str, aspect_ratio: str = "1:1", steps: int | None = None) -> GeneratedImage:
        width, height = _dimensions(aspect_ratio, self.max_side)
        step_count = steps or self.default_steps
        try:
            return await asyncio.to_thread(self._generate_sync, prompt, width, height, step_count)
        except ImageError:
            raise
        except Exception as exc:
            raise ImageError(f"Image generation failed: {exc}") from exc


class RemoteImageService:
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        if not settings.image_service_url:
            raise ImageError("IMAGE_BACKEND=remote requires IMAGE_SERVICE_URL.")
        self.url = settings.image_service_url
        self.token = settings.image_service_token
        self.timeout = settings.image_timeout_seconds
        self.transport = transport

    async def generate(self, prompt: str, aspect_ratio: str = "1:1", steps: int | None = None) -> GeneratedImage:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["X-Image-Token"] = self.token
        payload = {"prompt": prompt, "aspect_ratio": aspect_ratio, "steps": steps}
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, connect=10.0),
                transport=self.transport,
            ) as client:
                response = await client.post(self.url, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise ImageError(f"Could not reach the image service: {exc}") from exc
        if response.status_code >= 400:
            raise ImageError(f"Image service returned {response.status_code}: {response.text[:300]}")

        content_type = response.headers.get("content-type", "")
        if content_type.startswith("image/"):
            data = response.content
        else:
            try:
                body = response.json()
                data = base64.b64decode(body["image_base64"])
            except Exception as exc:
                raise ImageError("Image service returned an unexpected response.") from exc

        try:
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
        except Exception as exc:
            raise ImageError("Image service returned invalid image data.") from exc
        return GeneratedImage(data=data, width=width, height=height)


def create_image_service(settings: Settings) -> ImageService:
    backend = settings.image_backend.lower()
    if backend == "remote":
        return RemoteImageService(settings)
    if backend == "local":
        return LocalDiffusersImageService(settings)
    raise ImageError(f"Unknown IMAGE_BACKEND: {settings.image_backend}")


def store_image(settings: Settings, db, client_id: str, prompt: str, generated: GeneratedImage) -> dict:
    import uuid

    settings.images_dir.mkdir(parents=True, exist_ok=True)
    image_id = uuid.uuid4().hex
    filename = f"{image_id}.png"
    (settings.images_dir / filename).write_bytes(generated.data)
    return db.add_image(
        client_id,
        prompt=prompt,
        filename=filename,
        width=generated.width,
        height=generated.height,
    )
