from typing import Literal

from pydantic import BaseModel, Field


Language = Literal["auto", "en", "ja"]
WebMode = Literal["auto", "on", "off"]
Persona = Literal["default", "tutor", "engineer", "japan"]
Theme = Literal["system", "light", "dark"]
AspectRatio = Literal["1:1", "16:9", "9:16", "4:3", "3:4"]


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=8000)
    web_search: WebMode | None = None
    language: Language | None = None
    persona: Persona | None = None


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class PreferencesUpdate(BaseModel):
    language: Language | None = None
    web_search: WebMode | None = None
    persona: Persona | None = None
    custom_instructions: str | None = Field(default=None, max_length=1500)
    theme: Theme | None = None
    ui_language: Literal["auto", "en", "ja"] | None = None


class ImageGenerateRequest(BaseModel):
    prompt: str = Field(min_length=2, max_length=1000)
    conversation_id: str | None = None
    aspect_ratio: AspectRatio = "1:1"
    steps: int | None = Field(default=None, ge=1, le=8)
