"""What the steps that ask Claude share: the model, the images it is shown, its answers as
JSON in a given form, and their cost. The steps are structure.py (each page's systems and
measures counted), vision.py (the first page), reader.py (each system again, with
Audiveris's reading as a draft) and fresh.py (each system where Audiveris read too little).
They run only with ANTHROPIC_API_KEY set.

Each answer is kept in the run's work folder (record), named for what was asked and by a
fingerprint of the exact request, so that eval/replay.py can give it again (recorded) and
check every step after Claude's answers without asking Claude."""

import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path

from PIL import Image

MODEL = "claude-opus-5-5"
PRICE = (4, 20)  # dollars per million tokens in and out
MAX_EDGE, MAX_AREA = 2576, 3_700_000  # the largest image the model sees in full detail
MAX_IMAGE_BYTES = 3_500_000  # the API takes 5 MB an image after base64
CURSIVE = ("Hebrew written by hand is often in cursive script, whose letters look unlike printed ones "
           '(a cursive alef is drawn much like "lc"): read it as such.')
RECORD: Path | None = None  # the folder each answer is kept in, set by record()
REUSE = False  # whether an answer kept in RECORD is given again, set by record()


def available() -> bool:
    """Whether Claude may be asked: only with ANTHROPIC_API_KEY set, which the web app takes
    away from the jobs of an account whose mark says Claude does not read for it."""
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def client(timeout: float):
    """A client to ask Claude through, waiting at most timeout seconds for an answer."""
    import anthropic

    return anthropic.Anthropic(timeout=timeout)


def record(folder: Path | None, reuse: bool = False) -> None:
    """Keep every answer from now on in folder (made at the first); None keeps none. With
    reuse, an answer already kept there for the very same request is given without asking."""
    global RECORD, REUSE
    RECORD, REUSE = folder, reuse and folder is not None


def image_block(img: Image.Image, max_zoom: float = math.inf) -> dict:
    """An image for a message, scaled to the most the model sees in full detail (enlarged at
    most max_zoom times); PNG, or JPEG where that is too large (a noisy scan)."""
    k = min(max_zoom, MAX_EDGE / max(img.size), (MAX_AREA / (img.width * img.height)) ** 0.5)
    img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    media = "image/png"
    if buf.tell() > MAX_IMAGE_BYTES:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        media = "image/jpeg"
    return {"type": "image", "source": {"type": "base64", "media_type": media,
                                        "data": base64.standard_b64encode(buf.getvalue()).decode()}}


def answer(client, messages: list[dict], schema: dict, max_tokens: int,
           what: str = "answer") -> tuple[dict | None, float, str]:
    """Claude's answer in the form of schema (None unless it finished), its cost in dollars,
    and why it stopped; what names the question in the file the answer is kept in."""
    if REUSE:
        got, _, stop = recorded(RECORD, client, messages, schema, max_tokens, what)
        if stop != "not recorded":
            return got, 0.0, stop  # paid for before
    response = client.messages.create(model=MODEL, max_tokens=max_tokens, messages=messages,
                                      output_config={"format": {"type": "json_schema", "schema": schema}})
    cost = (response.usage.input_tokens * PRICE[0] + response.usage.output_tokens * PRICE[1]) / 1e6
    got = None
    if response.stop_reason == "end_turn":
        got = json.loads(next(b.text for b in response.content if b.type == "text"))
    if RECORD is not None:
        RECORD.mkdir(parents=True, exist_ok=True)
        kept = {"what": what, "asked": _texts(messages), "answer": got, "cost": cost, "stop": response.stop_reason}
        path = RECORD / f"{what} {_fingerprint(messages, schema, max_tokens)}.json"
        path.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    return got, cost, response.stop_reason


def _texts(messages: list[dict]) -> list[str]:
    """The text of a request, without its images, for whoever reads a kept answer."""
    out = []
    for m in messages:
        if isinstance(m["content"], str):
            out.append(m["content"])
        else:
            out += [b["text"] for b in m["content"] if b.get("type") == "text"]
    return out


def _fingerprint(messages: list[dict], schema: dict, max_tokens: int) -> str:
    """Of a request exactly as sent, images included."""
    request = json.dumps([MODEL, messages, schema, max_tokens], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(request.encode("utf-8")).hexdigest()[:16]


def recorded(folder: Path, client, messages: list[dict], schema: dict, max_tokens: int,
             what: str = "answer") -> tuple[dict | None, float, str]:
    """In place of answer(): the answer kept in folder for this very request, without asking
    Claude; no answer where none was kept (a request the code now makes differently)."""
    path = next(folder.glob(f"* {_fingerprint(messages, schema, max_tokens)}.json"), None)
    if path is None:
        return None, 0.0, "not recorded"
    kept = json.loads(path.read_text(encoding="utf-8"))
    return kept["answer"], kept["cost"], kept["stop"]
