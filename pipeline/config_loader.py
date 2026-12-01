"""
Shared environment, path, and LLM client helpers for bea_project.

Loads `.env` from `bea_project/.env` first, falling back to the parent
hackathon workspace `.env` so API keys and shared weights work seamlessly.
"""
import json
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PARENT_ROOT = PROJECT_ROOT.parent


def init_env() -> None:
    """Load environment variables and configure shared DeepFace/audio paths."""
    local_env = PROJECT_ROOT / ".env"
    parent_env = PARENT_ROOT / ".env"
    if local_env.exists():
        load_dotenv(local_env, override=False)
    if parent_env.exists():
        load_dotenv(parent_env, override=False)

    # Reuse pre-downloaded DeepFace weights in parent runtime if local cache is empty
    local_df = PROJECT_ROOT / "runtime" / "deepface_home"
    parent_df = PARENT_ROOT / "runtime" / "deepface_home"
    if "DEEPFACE_HOME" not in os.environ:
        if (local_df / ".deepface" / "weights").exists():
            os.environ["DEEPFACE_HOME"] = str(local_df)
        elif (parent_df / ".deepface" / "weights").exists():
            os.environ["DEEPFACE_HOME"] = str(parent_df)
        else:
            os.environ["DEEPFACE_HOME"] = str(local_df)

    os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

    # Reuse parent audio assets (kokoro-v1.0.onnx / voices) if not copied locally
    if "AUDIO_ROOT" not in os.environ:
        local_audio = PROJECT_ROOT / "audio"
        parent_audio = PARENT_ROOT / "audio"
        if (local_audio / "tts_kokoro" / "kokoro-v1.0.onnx").exists():
            os.environ["AUDIO_ROOT"] = str(local_audio)
        elif (parent_audio / "tts_kokoro" / "kokoro-v1.0.onnx").exists():
            os.environ["AUDIO_ROOT"] = str(parent_audio)


def get_openrouter_client() -> OpenAI | None:
    init_env()
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return None
    return OpenAI(
        base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        api_key=key,
    )


def get_nvidia_client() -> OpenAI | None:
    init_env()
    key = os.getenv("NVIDIA_API_KEY")
    if not key:
        return None
    return OpenAI(
        base_url=os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"),
        api_key=key,
    )


def parse_json_response(text: str, default=None):
    """Parse strict or fenced JSON object/array from an LLM response."""
    if default is None:
        default = {}
    if not text:
        return default
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    pattern = r"\[.*\]" if isinstance(default, list) else r"\{.*\}"
    match = re.search(pattern, cleaned, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return default
