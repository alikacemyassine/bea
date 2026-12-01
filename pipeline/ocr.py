"""
Deep OCR module for ID cards and KYC documents.

Primary: NVIDIA `nvidia/nemotron-parse`.
Fallback: OpenRouter Vision (`google/gemini-2.5-flash` or configured model)
so bilingual Arabic/French IDs and PDFs still extract cleanly when NVIDIA is
unavailable or empty.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pipeline.config_loader import get_nvidia_client, get_openrouter_client, init_env


def encode_image_b64(image_path: str) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def _extract_parse_text(message) -> str:
    if getattr(message, "content", None):
        return message.content

    parts = []
    for tool_call in getattr(message, "tool_calls", []) or []:
        function = getattr(tool_call, "function", None)
        arguments = getattr(function, "arguments", None)
        if not arguments:
            continue
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError:
            parts.append(arguments)
            continue
        for page in parsed:
            if isinstance(page, list):
                for block in page:
                    if isinstance(block, dict) and block.get("text"):
                        parts.append(block["text"].replace("<br>", "\n"))
            elif isinstance(page, dict) and page.get("text"):
                parts.append(page["text"].replace("<br>", "\n"))
    return "\n".join(parts)


def _ocr_with_nvidia(img_path: str, b64: str) -> str:
    client = get_nvidia_client()
    if not client:
        return ""
    model = os.getenv("NVIDIA_OCR_MODEL", "nvidia/nemotron-parse")
    response = client.chat.completions.create(
        model=model,
        messages=[{
            "role": "user",
            "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}],
        }],
        max_tokens=4096,
    )
    return _extract_parse_text(response.choices[0].message).strip()


def _ocr_with_openrouter(b64: str) -> str:
    client = get_openrouter_client()
    if not client:
        return ""
    model = os.getenv("OPENROUTER_VISION_MODEL", "google/gemini-2.5-flash")
    response = client.chat.completions.create(
        model=model,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": (
                        "Perform exact verbatim OCR on this identity or banking KYC document. "
                        "Preserve Arabic, French, English text, numbers, dates, and MRZ lines (<<<) accurately. "
                        "Return only raw extracted text."
                    ),
                },
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ],
        }],
        max_tokens=2048,
        temperature=0.0,
    )
    return (response.choices[0].message.content or "").strip()


def _ocr_single_image(img_path: str, prefer_openrouter: bool) -> str:
    print(f"  [run_ocr] Processing {os.path.basename(img_path)}...")
    b64 = encode_image_b64(img_path)
    providers = (
        [("openrouter", lambda: _ocr_with_openrouter(b64)), ("nvidia", lambda: _ocr_with_nvidia(img_path, b64))]
        if prefer_openrouter
        else [("nvidia", lambda: _ocr_with_nvidia(img_path, b64)), ("openrouter", lambda: _ocr_with_openrouter(b64))]
    )
    for provider_name, fn in providers:
        try:
            page_text = fn()
            if page_text:
                return page_text
        except Exception as exc:
            print(f"  [run_ocr] {provider_name} failed for {os.path.basename(img_path)}: {exc}")
    return ""


def run_ocr(image_paths: list[str], prefer_openrouter: bool = True) -> str:
    """Run Deep OCR across all document page images (concurrently when >1 page) and join pages."""
    init_env()
    if not image_paths:
        return ""
    if len(image_paths) == 1:
        text = _ocr_single_image(image_paths[0], prefer_openrouter)
        return text

    with ThreadPoolExecutor(max_workers=min(4, len(image_paths))) as pool:
        pages = list(pool.map(lambda p: _ocr_single_image(p, prefer_openrouter), image_paths))

    return "\n\n--- PAGE BREAK ---\n\n".join(t for t in pages if t)
