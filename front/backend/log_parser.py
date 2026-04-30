from __future__ import annotations

import re
from typing import Any

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
LLM_ACK_RE = re.compile(r"\s*\[tts -> llm\] received\s*:\s*.*$")

VOICE_NOISE_PREFIXES = (
    "Num devices:",
    "Use device:",
    "Name:",
    "Max input channels:",
    "portaudio error:",
    "Started ",
    "This program uses streaming models",
)

LLM_NOISE_PREFIXES = (
    "rkllm init start",
    "rkllm init success",
    "rkllm init failed",
    "程序即将退出",
    "I rkllm:",
    "W rkllm:",
    "E rkllm:",
    "D rkllm:",
)

TTS_NOISE_PREFIXES = (
    "Usage:",
)


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def build_event(event_type: str, service: str, text: str | None = None, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"type": event_type, "service": service}
    if text is not None:
        payload["text"] = text
    payload.update(extra)
    return payload


def parse_line(
    service: str,
    stream_name: str,
    raw_line: str,
    context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    clean = strip_ansi(raw_line).strip()
    events = [build_event("raw_log", service, raw=clean or raw_line.rstrip("\n"), stream=stream_name)]
    parser_context = context if context is not None else {}

    if not clean:
        return events

    if service == "voice":
        events.extend(_parse_voice(clean))
    elif service == "llm":
        events.extend(_parse_llm(clean, parser_context))
    elif service == "tts":
        events.extend(_parse_tts(clean))

    return events


def _parse_voice(line: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    if line.startswith("[llm -> voice] received:"):
        reply = line.split(":", 1)[1].strip()
        if reply:
            events.append(build_event("voice_reply", "voice", reply))
        return events

    if line.startswith("[tts -> voice] received:"):
        events.append(build_event("tts_done", "voice", line.split(":", 1)[1].strip()))
        return events

    if _starts_with_any(line, VOICE_NOISE_PREFIXES) or line.startswith("* "):
        return events

    if _looks_like_text_payload(line):
        events.append(build_event("asr_text", "voice", line))

    return events


def _parse_llm(line: str, context: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    voice_match = re.match(r"^\[voice -> llm\] received\s*:\s*(.*)$", line)
    if voice_match:
        prompt = voice_match.group(1).strip()
        if prompt:
            events.append(build_event("llm_input", "llm", prompt))
        return events

    tts_match = re.match(r"^\[tts -> llm\] received\s*:\s*(.*)$", line)
    if tts_match:
        ack = tts_match.group(1).strip()
        events.append(build_event("tts_ack", "llm", ack))
        return events

    if line.startswith("\\run error"):
        events.append(build_event("error", "llm", line))
        return events

    if _starts_with_any(line, LLM_NOISE_PREFIXES):
        return events

    cleaned = _strip_llm_runtime_suffix(line)
    cleaned = _strip_think_content(cleaned, context)
    if not cleaned:
        return events

    if _looks_like_text_payload(cleaned):
        events.append(build_event("llm_output", "llm", cleaned))

    return events


def _parse_tts(line: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    if line.startswith("[llm -> tts] received:"):
        payload = line.split(":", 1)[1].strip()
        cleaned = payload.replace(" END", "").strip()
        if cleaned:
            events.append(build_event("tts_text", "tts", cleaned))
        return events

    if line.startswith("[TTS infer] Inferring text:"):
        payload = line.split(":", 1)[1].strip()
        if payload:
            events.append(build_event("tts_text", "tts", payload))
        return events

    if line.startswith("[voice -> tts] received:"):
        events.append(build_event("tts_gate", "tts", line.split(":", 1)[1].strip()))
        return events

    if _starts_with_any(line, TTS_NOISE_PREFIXES):
        return events

    return events


def _starts_with_any(line: str, prefixes: tuple[str, ...]) -> bool:
    return any(line.startswith(prefix) for prefix in prefixes)


def _strip_llm_runtime_suffix(line: str) -> str:
    return LLM_ACK_RE.sub("", line).strip()


def _strip_think_content(line: str, context: dict[str, Any]) -> str:
    remaining = line
    parts: list[str] = []
    in_think = bool(context.get("llm_in_think"))

    while remaining:
        if in_think:
            end = remaining.find("</think>")
            if end == -1:
                context["llm_in_think"] = True
                return ""
            remaining = remaining[end + len("</think>") :]
            in_think = False
            continue

        start = remaining.find("<think>")
        if start == -1:
            parts.append(remaining)
            break

        parts.append(remaining[:start])
        remaining = remaining[start + len("<think>") :]
        in_think = True

    context["llm_in_think"] = in_think
    cleaned = "".join(parts).replace("<think>", "").replace("</think>", "").strip()
    return cleaned


def _looks_like_text_payload(line: str) -> bool:
    if len(line) < 2 or len(line) > 300:
        return False

    if line.startswith("[") and "]" in line:
        return False

    if any(token in line for token in ("--tokens=", "--encoder=", "--decoder=", "--joiner=")):
        return False

    letters = sum(1 for char in line if char.isalpha())
    digits = sum(1 for char in line if char.isdigit())
    cjk = sum(1 for char in line if "\u4e00" <= char <= "\u9fff")
    punctuation = sum(1 for char in line if char in ":/=_")

    return (letters + cjk) >= 2 and punctuation < max(8, digits + 4)
