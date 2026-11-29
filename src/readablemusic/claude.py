"""What the steps that ask Claude share: the model, the images it is shown, its answers as
JSON in a given form, and their cost. The steps are structure.py (each page's systems and
measures counted), vision.py (the first page), reader.py (each system again, with
Audiveris's reading as a draft) and fresh.py (each system where Audiveris read too little).
They run only with ANTHROPIC_API_KEY set."""

import base64
import io
import json
import math

from PIL import Image

MODEL = "claude-opus-5-5"
PRICE = (4, 20)  # dollars per million tokens in and out
MAX_EDGE, MAX_AREA = 2576, 3_700_000  # the largest image the model sees in full detail
MAX_IMAGE_BYTES = 3_500_000  # the API takes 5 MB an image after base64
CURSIVE = ("Hebrew written by hand is often in cursive script, whose letters look unlike printed ones "
           '(a cursive alef is drawn much like "lc"): read it as such.')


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


def answer(client, messages: list[dict], schema: dict, max_tokens: int) -> tuple[dict | None, float, str]:
    """Claude's answer in the form of schema (None unless it finished), its cost in dollars,
    and why it stopped."""
    response = client.messages.create(model=MODEL, max_tokens=max_tokens, messages=messages,
                                      output_config={"format": {"type": "json_schema", "schema": schema}})
    cost = (response.usage.input_tokens * PRICE[0] + response.usage.output_tokens * PRICE[1]) / 1e6
    if response.stop_reason != "end_turn":
        return None, cost, response.stop_reason
    return json.loads(next(b.text for b in response.content if b.type == "text")), cost, response.stop_reason
