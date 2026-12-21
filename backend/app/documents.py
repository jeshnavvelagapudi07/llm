from __future__ import annotations

import io
import mimetypes
from pathlib import Path

from pypdf import PdfReader

TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".json", ".rst", ".log"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | {".pdf"}


def safe_filename(filename: str | None) -> str:
    name = Path(filename or "document").name.strip()
    return (name or "document")[:200]


def guess_mime_type(filename: str, content_type: str | None) -> str:
    guessed = mimetypes.guess_type(filename)[0]
    return guessed or content_type or "application/octet-stream"


def extract_pages(filename: str, content_type: str | None, data: bytes) -> list[tuple[int | None, str]]:
    extension = Path(filename).suffix.lower()
    is_pdf = extension == ".pdf" or data[:5] == b"%PDF-" or (content_type or "") == "application/pdf"

    if is_pdf:
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception as exc:
                    raise ValueError("This PDF is password protected.") from exc
            pages: list[tuple[int | None, str]] = []
            extracted_chars = 0
            for index, page in enumerate(reader.pages, start=1):
                try:
                    text = page.extract_text() or ""
                except Exception:
                    text = ""
                extracted_chars += len(text.strip())
                if text.strip():
                    pages.append((index, text))
            if extracted_chars < 10:
                raise ValueError(
                    "No selectable text was found in this PDF. Scanned PDFs need OCR, which is not supported yet."
                )
            return pages
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Could not read this PDF: {exc}") from exc

    if extension not in TEXT_EXTENSIONS and not (content_type or "").startswith("text/"):
        raise ValueError("Unsupported file type. Upload a PDF, Markdown, TXT, CSV, or JSON file.")

    for encoding in ("utf-8-sig", "utf-8", "cp932", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("Could not decode this text file.")
    if not text.strip():
        raise ValueError("This file is empty.")
    return [(None, text)]
