"""Self-hosted image endpoint (sd-turbo) for Ruri, deployed on Modal's free credits.

Deploy once:
    pip install modal
    modal token new
    modal secret create ruri-image-secret RURI_IMAGE_TOKEN=<your-token>
    modal deploy modal/image_server.py

Then set on the Ruri backend:
    IMAGE_BACKEND=remote
    IMAGE_SERVICE_URL=https://<your-workspace>--ruri-image-web.modal.run/generate
    IMAGE_SERVICE_TOKEN=<same token>

The endpoint accepts the same JSON body the backend sends:
    {"prompt": "...", "aspect_ratio": "1:1", "steps": 2}
and answers {"image_base64": "...", "width": W, "height": H}.
"""

from __future__ import annotations

import base64
import io
import os
import threading

import modal

APP_NAME = "ruri-image"
MODEL_ID = "stabilityai/sd-turbo"

ASPECTS = {
    "1:1": (512, 512),
    "16:9": (768, 432),
    "9:16": (432, 768),
    "4:3": (640, 480),
    "3:4": (480, 640),
}
MAX_SIDE = 768

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.4.1",
        "diffusers>=0.31",
        "transformers>=4.44",
        "accelerate>=0.33",
        "safetensors",
        "pillow",
        "fastapi[standard]",
    )
    .env({"HF_HOME": "/cache"})
)

cache_volume = modal.Volume.from_name("ruri-sd-turbo", create_if_missing=True)
app = modal.App(APP_NAME)


@app.cls(
    image=image,
    gpu="T4",
    volumes={"/cache": cache_volume},
    secrets=[modal.Secret.from_name("ruri-image-secret")],
    scaledown_window=180,
    timeout=600,
)
class ImageServer:
    @modal.enter()
    def load(self) -> None:
        import torch
        from diffusers import AutoPipelineForText2Image

        self.torch = torch
        self.lock = threading.Lock()
        try:
            self.pipe = AutoPipelineForText2Image.from_pretrained(
                MODEL_ID, torch_dtype=torch.float16, variant="fp16"
            )
        except OSError:
            self.pipe = AutoPipelineForText2Image.from_pretrained(MODEL_ID, torch_dtype=torch.float16)
        self.pipe = self.pipe.to("cuda")
        self.pipe.set_progress_bar_config(disable=True)
        cache_volume.commit()

    @modal.asgi_app()
    def web(self):
        from fastapi import FastAPI, Header, HTTPException
        from pydantic import BaseModel, Field

        api = FastAPI(title="Ruri image service")
        expected_token = os.environ.get("RURI_IMAGE_TOKEN", "")

        class GenerateBody(BaseModel):
            prompt: str = Field(min_length=2, max_length=1000)
            aspect_ratio: str = "1:1"
            steps: int | None = Field(default=None, ge=1, le=8)

        @api.get("/health")
        def health() -> dict:
            return {"status": "ok", "model": MODEL_ID}

        @api.post("/generate")
        def generate(body: GenerateBody, x_image_token: str | None = Header(default=None, alias="X-Image-Token")) -> dict:
            if expected_token and x_image_token != expected_token:
                raise HTTPException(status_code=401, detail="Invalid image token.")
            if not expected_token:
                raise HTTPException(status_code=503, detail="RURI_IMAGE_TOKEN secret is not set.")
            width, height = ASPECTS.get(body.aspect_ratio, ASPECTS["1:1"])
            if max(width, height) > MAX_SIDE:
                scale = MAX_SIDE / max(width, height)
                width = max(256, int(width * scale) // 8 * 8)
                height = max(256, int(height * scale) // 8 * 8)
            steps = body.steps or 2
            generator = self.torch.Generator(device="cuda").manual_seed(
                int.from_bytes(os.urandom(4), "big") % (2**31)
            )
            with self.lock, self.torch.inference_mode():
                result = self.pipe(
                    prompt=body.prompt,
                    num_inference_steps=steps,
                    guidance_scale=0.0,
                    width=width,
                    height=height,
                    generator=generator,
                )
            picture = result.images[0].convert("RGB")
            buffer = io.BytesIO()
            picture.save(buffer, format="PNG")
            return {
                "image_base64": base64.b64encode(buffer.getvalue()).decode("ascii"),
                "width": picture.width,
                "height": picture.height,
            }

        return api
