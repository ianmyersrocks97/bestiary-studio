from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Callable, Iterator, Optional

_MAX_CONTENT_CHARS = 8000
_MAX_LINE_BYTES = 256 * 1024
_ABBREVIATIONS = ("dr.", "mr.", "ms.", "e.g.")
_SENTENCE_END = ".?!"
_CLAUSE_BREAK = ",;:"
_MAX_WORD_BOUNDARY = 18
_MIN_CLAUSE_WORDS = 8


class PhraseBuffer:
    """Incrementally splits spoken text into short spoken phrases.

    Keeps every spoken character in order across chunks and flushes the
    remaining text on finish(). Designed for low-latency streaming TTS:
    sentence punctuation wins, then clauses after enough words, then a
    soft word cap so unpunctuated text still arrives in a timely way.
    """

    def __init__(self) -> None:
        self._pending: Optional[str] = None

    @staticmethod
    def _ends_with_abbreviation(text: str) -> bool:
        return bool(re.search(r"(?:\b(?:dr|mr|ms|mrs|prof|sr|jr|st|vs|etc)|\be\.g|\bi\.e)\.$", text, re.I))

    @staticmethod
    def _is_decimal(text: str, pos: int) -> bool:
        if text[pos] != ".":
            return False
        return pos > 0 and pos + 1 < len(text) and text[pos - 1].isdigit() and text[pos + 1].isdigit()

    def _find_split(self, text: str) -> Optional[int]:
        """Return an index to split at, or None when text should buffer more."""
        if not text:
            return None
        word_count = 0
        in_word = False
        for i, ch in enumerate(text):
            if ch.isspace():
                if in_word:
                    word_count += 1
                    in_word = False
                if word_count >= _MAX_WORD_BOUNDARY:
                    return i
                continue
            if not in_word:
                in_word = True
            if ch in _SENTENCE_END:
                if self._is_decimal(text, i):
                    continue
                if self._ends_with_abbreviation(text[: i + 1]):
                    continue
                j = i + 1
                while j < len(text) and text[j] in "\"'`\u2019\u201d)]}":
                    j += 1
                # Wait for a following boundary. A token ending in '3.' may
                # continue with '14', and a closing quote may arrive next.
                if j < len(text) and text[j].isspace():
                    return j
            elif ch in _CLAUSE_BREAK:
                clause = text[: i + 1]
                words = [w for w in clause.split() if any(c.isalnum() for c in w)]
                if len(words) >= _MIN_CLAUSE_WORDS:
                    j = i + 1
                    while j < len(text) and text[j] in " \t":
                        j += 1
                    return j
        return None

    def feed(self, text: str) -> list[str]:
        if not text:
            return []
        if self._pending is not None:
            text = self._pending + text
            self._pending = None
        phrases: list[str] = []
        while text:
            split = self._find_split(text)
            if split is None:
                self._pending = text
                return phrases
            phrase = text[:split]
            rest = text[split:]
            stripped = phrase.strip()
            if stripped:
                phrases.append(stripped)
            text = rest
        return phrases

    def finish(self) -> list[str]:
        if self._pending is None:
            return []
        text = self._pending
        self._pending = None
        stripped = text.strip()
        return [stripped] if stripped else []


def stream_phrases(
    endpoint: str,
    model: str,
    persona: str,
    question: str,
    *,
    is_current: Callable[[], bool] = lambda: True,
    on_first_token: Optional[Callable[[], None]] = None,
    on_first_phrase: Optional[Callable[[], None]] = None,
    timeout: float = 18,
) -> Iterator[str]:
    """Stream short spoken phrases from an Ollama /api/chat NDJSON response.

    Yields nonempty short spoken phrases. Stops (returning no more output) as
    soon as ``is_current`` returns False. Raises RuntimeError on HTTP error,
    malformed/oversize NDJSON lines, or oversize total content. The HTTP
    response is closed on cancellation or exception.
    """
    url = endpoint.rstrip("/") + "/api/chat"
    payload = {
        "model": model,
        "stream": True,
        "think": False,
        "keep_alive": "30m",
        "messages": [
            {
                "role": "system",
                "content": persona[:6000] + "\nAnswer the host directly in character. Start with a complete, meaningful sentence of at most eight words, then at most one brief sentence. No private reasoning.",
            },
            {"role": "user", "content": question[:4000]},
        ],
        "options": {"num_ctx": 4096, "num_predict": 160},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    response = None
    emitted_first_phrase = False
    seen_first_token = False
    total_chars = 0
    buffer = PhraseBuffer()
    try:
        if not is_current():
            return
        response = urllib.request.urlopen(req, timeout=timeout)
        for raw in response:
            if not is_current():
                return
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            if len(raw) > _MAX_LINE_BYTES:
                raise RuntimeError("ndjson_line_oversize")
            try:
                doc = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError("malformed_ndjson_line") from exc
            if not isinstance(doc, dict):
                raise RuntimeError("malformed_ndjson_line")
            if "error" in doc:
                raise RuntimeError(f"chat_error:{doc.get('error')}")
            message = doc.get("message", {})
            content = message.get("content", "") if isinstance(message, dict) else ""
            if not isinstance(content, str):
                raise RuntimeError("invalid_chat_content")
            if content.strip() and not seen_first_token:
                seen_first_token = True
                if on_first_token is not None:
                    on_first_token()
            total_chars += len(content)
            if total_chars > _MAX_CONTENT_CHARS:
                raise RuntimeError("content_oversize")
            for phrase in buffer.feed(content):
                if not is_current():
                    return
                if not emitted_first_phrase:
                    emitted_first_phrase = True
                    if on_first_phrase is not None:
                        on_first_phrase()
                yield phrase
            if doc.get("done"):
                if not is_current():
                    return
                for phrase in buffer.finish():
                    if not is_current():
                        return
                    if not emitted_first_phrase:
                        emitted_first_phrase = True
                        if on_first_phrase is not None:
                            on_first_phrase()
                    yield phrase
                return
        if not is_current():
            return
        for phrase in buffer.finish():
            if not is_current():
                return
            if not emitted_first_phrase:
                emitted_first_phrase = True
                if on_first_phrase is not None:
                    on_first_phrase()
            yield phrase
    except urllib.error.URLError as exc:
        raise RuntimeError(f"chat_unavailable:{exc}") from exc
    except RuntimeError:
        raise
    except Exception as exc:  # noqa: BLE001 - network/decoding failures become RuntimeError
        raise RuntimeError(f"chat_stream_failed:{exc}") from exc
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:  # noqa: BLE001 - best effort close
                pass
