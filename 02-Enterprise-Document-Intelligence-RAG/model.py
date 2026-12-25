"""Fetch only tokenizer and quantized weights at one repository revision."""

import json, urllib.request as web
from pathlib import Path

repo = "Xenova/all-MiniLM-L6-v2"
folder = Path(".cache/model")
if __name__ == "__main__":
    folder.mkdir(parents=True, exist_ok=True)
    pin = Path("revision.txt")
    rev = (
        pin.read_text().strip()
        if pin.exists()
        else json.load(
            web.urlopen("https://huggingface.co/api/models/" + repo, timeout=25)
        )["sha"]
    )
    for name in ["tokenizer.json", "onnx/model_quantized.onnx"]:
        with web.urlopen(
            f"https://huggingface.co/{repo}/resolve/{rev}/{name}", timeout=60
        ) as r:
            data = r.read(32000001)
            assert 100000 < len(data) <= 32000000
            (folder / Path(name).name).write_bytes(data)
    pin.write_text(rev)
