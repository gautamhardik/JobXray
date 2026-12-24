"""Build the folder that is deployed to Vercel as the API: python -m scripts.vercel_bundle

Vercel runs the API as a function with no browser and a size limit, so the folder holds the
application and the locked requirements without the page browser and the local screenshot reader.
Deploy it with: vercel deploy --prod --cwd .vercel-api
"""

import json
import re
import shutil
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
OUT = BACKEND / ".vercel-api"
LEFT_OUT = {"playwright", "rapidocr", "onnxruntime", "uvicorn"}  # none of them can be used inside a function


def _blocks(lock: str) -> list[tuple[str, list[str], str]]:
    """(name, the packages that need it, text) for each locked package."""
    found = []
    for text in re.split(r"\n(?=[A-Za-z0-9][\w.\-]*==)", lock.strip()):
        name = re.match(r"[\w.\-]+", text)
        if not name or "==" not in text.split("\n", 1)[0]:
            continue
        via = re.search(r"# via((?:\n? +#?[^\n]*)*)", text)
        needed_by = re.findall(r"[\w.\-]+", via.group(1).replace("#", " ")) if via else []
        needed_by = [n.lower().replace("_", "-") for n in needed_by if n not in ("r", "requirements.in")]
        direct = bool(via and "requirements.in" in via.group(1))
        found.append((name.group(0).lower().replace("_", "-"), needed_by + (["<direct>"] if direct else []), text))
    return found


def slim(lock: str) -> str:
    blocks = _blocks(lock)
    gone = set(LEFT_OUT)
    while True:  # a package goes when everything that needed it has gone
        more = {name for name, needed_by, _ in blocks if name not in gone and needed_by and all(n in gone for n in needed_by)}
        if not more:
            break
        gone |= more
    return "\n".join(text for name, _, text in blocks if name not in gone) + "\n"


def build() -> Path:
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(BACKEND / "app", OUT / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (OUT / "requirements.txt").write_text(slim((BACKEND / "requirements.txt").read_text(encoding="utf-8")), encoding="utf-8")
    (OUT / "vercel.json").write_text(json.dumps({
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "functions": {"app/main.py": {"maxDuration": 300}},
    }, indent=2) + "\n", encoding="utf-8")
    kept = OUT / ".vercel"  # the link to the Vercel project, if this folder was deployed before
    saved = BACKEND / ".vercel-api.link"
    if saved.exists():
        shutil.copytree(saved, kept)
    return OUT


if __name__ == "__main__":
    out = build()
    names = re.findall(r"^([\w.\-]+)==", (out / "requirements.txt").read_text(encoding="utf-8"), re.M)
    print(f"{out}: {len(names)} packages: {', '.join(names)}")
