from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONT_ROOT = PROJECT_ROOT / "front"
BACKEND_ROOT = FRONT_ROOT / "backend"
FRONTEND_ROOT = FRONT_ROOT / "frontend"
SCRIPTS_ROOT = FRONT_ROOT / "scripts"
RUNTIME_ROOT = FRONT_ROOT / "runtime_logs"

HTTP_HOST = os.getenv("RK_FRONT_HOST", "0.0.0.0")
HTTP_PORT = int(os.getenv("RK_FRONT_PORT", "8090"))

EVENT_HISTORY_LIMIT = 500
LOG_HISTORY_LIMIT = 400

START_ORDER = ("tts", "llm", "voice")
STOP_ORDER = ("voice", "llm", "tts")

SERVICE_DEFINITIONS = {
    "tts": {
        "name": "TTS",
        "script": SCRIPTS_ROOT / "start_tts.sh",
        "cwd": str(PROJECT_ROOT),
        "warmup_seconds": 2.0,
    },
    "llm": {
        "name": "LLM",
        "script": SCRIPTS_ROOT / "start_llm.sh",
        "cwd": str(PROJECT_ROOT),
        "warmup_seconds": 10.0,
    },
    "voice": {
        "name": "Voice",
        "script": SCRIPTS_ROOT / "start_voice.sh",
        "cwd": str(PROJECT_ROOT),
        "warmup_seconds": 1.5,
    },
}
