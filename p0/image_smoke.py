"""Exercise the configured Falconsai image checkpoint on a synthetic landscape."""
import base64
import io
import os

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from main import app


def main() -> None:
    if not os.environ.get("KAVACH_IMAGE_MODEL_PATH"):
        raise SystemExit("Set KAVACH_IMAGE_MODEL_PATH to the local image checkpoint")
    with Image.new("RGB", (320, 240), "skyblue") as image:
        drawing = ImageDraw.Draw(image)
        drawing.ellipse((235, 20, 285, 70), fill="gold")
        drawing.polygon([(0, 180), (90, 80), (200, 180)], fill="slategray")
        drawing.rectangle((0, 180, 320, 240), fill="seagreen")
        with io.BytesIO() as buffer:
            image.save(buffer, format="PNG")
            payload = base64.b64encode(buffer.getvalue()).decode("ascii")

    with TestClient(app) as client:
        response = client.post("/v1/media/image/moderate", json={"data": payload})
        response.raise_for_status()
        result = response.json()
    assert result["decision"] == "REVIEW"
    assert result["coverage"] == "classifier", result["reason"]
    assert set(result["scores"]) == {"normal", "nsfw"}
    assert abs(sum(result["scores"].values()) - 1) < 1e-6
    print("Local image checkpoint returned both labels and routed to REVIEW.")


if __name__ == "__main__":
    main()
