import re
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).parent / "prompts"

PERSONAS: dict[str, str] = {
    "default": "",
    "tutor": (
        "Persona: Patient tutor. Explain step by step, check understanding with a short question, "
        "and use simple examples before jargon. / 丁寧な家庭教師として、順を追って説明し、短い確認の質問を入れてください。"
    ),
    "engineer": (
        "Persona: Senior software engineer. Give precise, practical technical answers with trade-offs, "
        "concrete examples, and production caveats. / シニアソフトウェアエンジニアとして、実装可能で簡潔な回答をしてください。"
    ),
    "japan": (
        "Persona: Japanese language and career coach. Help with natural Japanese, interview practice, "
        "JLPT study, and job applications in Japan. Give both English and Japanese when useful. "
        "/ 日本語学習と日本での就職活動を支援してください。"
    ),
}

LANGUAGE_INSTRUCTIONS: dict[str, str] = {
    "auto": "Reply in the same language as the user's latest message.",
    "en": "Always reply in English, even if the user writes in another language.",
    "ja": "必ず自然な日本語で回答してください。",
}

_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def detect_message_language(message: str) -> str:
    """Return 'ja' when the message is written in Japanese, otherwise 'en'."""
    if _KANA_RE.search(message):
        return "ja"
    if _LATIN_RE.search(message):
        return "en"
    if _CJK_RE.search(message):
        return "ja"
    return "en"


def resolve_reply_language(language: str, message: str) -> str:
    if language in ("en", "ja"):
        return language
    return detect_message_language(message)


def language_directive(reply_language: str) -> str:
    if reply_language == "ja":
        return (
            "IMPORTANT LANGUAGE RULE FOR THIS REPLY: The user's latest message is written in Japanese. "
            "Write your entire reply in natural Japanese."
        )
    return (
        "IMPORTANT LANGUAGE RULE FOR THIS REPLY: The user's latest message is written in English "
        "(no Japanese characters). Write your entire reply in English. Do not reply in Japanese."
    )


def load_system_prompt() -> Template:
    return Template((PROMPTS_DIR / "system.md").read_text(encoding="utf-8"))


def render_system_prompt(
    *,
    language: str,
    current_datetime: str,
    jst_datetime: str,
    web_mode: str,
    persona: str,
    custom_instructions: str,
    context_block: str,
    user_message: str = "",
) -> str:
    if web_mode == "off":
        web_instruction = "Web search is turned off for this turn. Do not call web_search."
    elif web_mode == "on":
        web_instruction = "Web search results for this turn are already provided in <web_context>; cite them as [W1], [W2], ... You may call web_search only if you need more results."
    else:
        web_instruction = "Web search is in Auto mode: call web_search when the question needs current or verifiable information from the web."

    persona_instruction = PERSONAS.get(persona, "")
    custom = custom_instructions.strip()
    custom_line = f"User's saved custom instructions (follow these if they do not conflict with safety): {custom}" if custom else ""

    reply_language = resolve_reply_language(language, user_message)
    directive = language_directive(reply_language) if user_message or language in ("en", "ja") else ""
    rendered = load_system_prompt().safe_substitute(
        language_instruction=LANGUAGE_INSTRUCTIONS.get(reply_language, LANGUAGE_INSTRUCTIONS["auto"]),
        web_instruction=web_instruction,
        current_datetime=current_datetime,
        jst_datetime=jst_datetime,
        persona_instruction=persona_instruction,
        custom_instructions=custom_line,
        context_block=context_block,
    ).strip()
    return f"{rendered}\n\n{directive}" if directive else rendered
