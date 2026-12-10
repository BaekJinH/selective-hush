"""Fetch pinned local-only blind-listening tools. None of these assets ship.

Only this preparation command uses the network. Model inference reads anonymous
local WAVs, uses a loopback-only process, and never sends audio to a provider.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
from urllib.request import Request, urlopen
import zipfile

ROOT = Path("work/r5-listener")
REV = "89b785438c8901d4635e42f50480ba5985a1bbf1"
HUB = "https://huggingface.co/ggml-org/Qwen2.5-Omni-7B-GGUF/resolve/" + REV + "/"
FILES = {
    "Qwen2.5-Omni-7B-Q4_K_M.gguf": "09883dff531dc56923a041c9c99c7c779e26ffde32caa83adeeb7502ec3b50fe",
    "mmproj-Qwen2.5-Omni-7B-Q8_0.gguf": "4a7bc5478a2ec8c5d186d63532eb22e75b79ba75ec3c0ce821676157318ef4ad",
}
TAG = "b12144"
NAME = "llama-" + TAG + "-bin-win-vulkan-x64.zip"


def request(url):
    return urlopen(Request(url, headers={"User-Agent": "SelectiveHush-local-corpus-preparation/1.0"}), timeout=180)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(4*1024**2):
            h.update(block)
    return h.hexdigest()


def fetch(entry):
    name, url, expected = entry
    file = ROOT / name
    if file.exists() and digest(file) == expected:
        return file
    tmp = file.with_suffix(file.suffix + ".part")
    with request(url) as src, tmp.open("wb") as out:
        shutil.copyfileobj(src, out, 1024**2)
    if digest(tmp) != expected:
        raise ValueError("Download hash mismatch: " + name)
    tmp.replace(file)
    print("Verified", name, file.stat().st_size, flush=True)
    return file


def main():
    ROOT.mkdir(exist_ok=True, parents=True)
    with request("https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/" + TAG) as r:
        release = json.load(r)
    asset = next(a for a in release["assets"] if a["name"] == NAME)
    expected = asset["digest"].split("sha256:")[1]
    entries = [(NAME, asset["browser_download_url"], expected)] + [
        (name, HUB + name, sha) for name, sha in FILES.items()]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fetch, entries))
    directory = (ROOT / "llama").resolve()
    with zipfile.ZipFile(ROOT / NAME) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            path = (directory / entry.filename).resolve()
            if directory not in path.parents:
                raise ValueError("Archive path traversal")
            path.parent.mkdir(exist_ok=True, parents=True)
            with archive.open(entry) as src, path.open("wb") as out:
                shutil.copyfileobj(src, out)
    print(json.dumps({"modelRevision": REV, "llamaTag": TAG, "files": dict(FILES, **{NAME: expected})}))


if __name__ == "__main__":
    main()
