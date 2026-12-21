import re

MAX_CHUNK_CHARS = 700
MIN_CHUNK_CHARS = 160
OVERLAP_CHARS = 90

_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?\.])\s*|\n+")


def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _hard_split(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    start = 0
    step = max(1, max_chars - overlap_chars)
    while start < len(text):
        end = min(len(text), start + max_chars)
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start += step
    return chunks


def _units(text: str, max_chars: int) -> list[str]:
    blocks = [block.strip() for block in re.split(r"\n{2,}|\n(?=#{1,6}\s)", text) if block.strip()]
    units: list[str] = []
    for block in blocks:
        if len(block) <= max_chars:
            units.append(block)
            continue
        sentences = [part.strip() for part in _SENTENCE_SPLIT.split(block) if part.strip()]
        for sentence in sentences:
            if len(sentence) <= max_chars:
                units.append(sentence)
            else:
                units.extend(_hard_split(sentence, max_chars, OVERLAP_CHARS))
    return units


def _tail_overlap(text: str, overlap_chars: int) -> str:
    if overlap_chars <= 0 or not text:
        return ""
    tail = text[-overlap_chars:]
    match = re.search(r"[。！？!?\.\n]\s*", tail)
    if match and len(tail) - match.end() >= overlap_chars // 2:
        return tail[match.end() :].strip()
    space = tail.find(" ")
    if space != -1 and len(tail) - space >= overlap_chars // 2:
        return tail[space + 1 :].strip()
    return tail.strip()


def chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS, overlap_chars: int = OVERLAP_CHARS) -> list[str]:
    normalized = _normalize(text)
    if not normalized:
        return []

    units = _units(normalized, max_chars)
    chunks: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        cleaned = current.strip()
        if cleaned:
            chunks.append(cleaned)
        current = ""

    for unit in units:
        candidate = f"{current}\n\n{unit}" if current else unit
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            overlap = _tail_overlap(current, min(overlap_chars, max(0, max_chars - len(unit) - 2)))
            if len(current) >= MIN_CHUNK_CHARS or not chunks:
                flush()
            else:
                flush()
            current = f"{overlap}\n\n{unit}" if overlap and len(overlap) + len(unit) + 2 <= max_chars else unit
        else:
            current = unit

        if len(current) > max_chars:
            pieces = _hard_split(current, max_chars, overlap_chars)
            chunks.extend(pieces[:-1])
            current = pieces[-1]

    flush()
    return chunks


def chunk_pages(pages: list[tuple[int | None, str]]) -> list[tuple[int | None, str]]:
    result: list[tuple[int | None, str]] = []
    for page_number, text in pages:
        for chunk in chunk_text(text):
            result.append((page_number, chunk))
    return result
