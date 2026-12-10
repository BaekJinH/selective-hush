"""Verify that the installable archive matches its unpacked build, entry by entry."""
import hashlib
import json
import argparse
import io
from pathlib import Path
from zipfile import ZipFile

parser = argparse.ArgumentParser(description=__doc__)
flags = parser.add_mutually_exclusive_group()
flags.add_argument("--r5-preview", dest="preview", action="store_const", const="r5-preview")
flags.add_argument("--r5-preview-c", dest="preview", action="store_const", const="r5-preview-c")
flags.add_argument("--selective-gunshot", dest="preview", action="store_const", const="selective-gunshot")
flags.add_argument("--fast-preview", dest="preview", action="store_const", const="fast-preview")
flags.add_argument("--component-preview", dest="preview", action="store_const", const="component-preview")
parser.add_argument("--delivered", type=Path, help="Also compare the actual versioned ZIP offered for installation.")
args = parser.parse_args()
preview = args.preview
selective = preview == "selective-gunshot"
component = preview == "component-preview"
root = Path(__file__).resolve().parents[2]
dist = root / "dist" / (preview or "")
extension = dist / "extension"
archive = dist / "selective-hush.zip"
output = root / "eval/evidence" / (preview.replace("r5","v5") if preview else "v4") / "package.json"
if selective:
    output = root / "eval/selective-context/package.json"
if preview == "fast-preview":
    output = root / "eval" / preview / "package.json"
if component:
    output = root / "eval/components-rt/hybrid/package.json"
files = {p.relative_to(extension).as_posix() for p in extension.rglob("*") if p.is_file()}
required = {"manifest.json", "detector-worker.js", "overlay.js", "assets/models/yamnet.tflite"}
if selective:
    required = {"manifest.json", "selective-gunshot.js", "overlay.js", "assets/GUNSHOT-MASK-NOTICE.txt",
                "offscreen.js", "popup.js", "_locales/ko/messages.json", "_locales/en/messages.json"}
if preview == "fast-preview":
    required.update({"offscreen.js", "popup.js", "tap.js", "fast-peak.js", "assets/models/NOTICE.txt"})
if component:
    required = {"manifest.json", "sw.js", "popup.html", "popup.js", "offscreen.js", "components.js",
                "reference-editor.html", "reference-editor.js", "assets/COMPONENT-MASK-NOTICE.txt"}
audio_suffixes = {".wav", ".flac", ".mp3", ".ogg", ".opus", ".m4a", ".aac", ".webm", ".mp4"}
with ZipFile(archive) as z:
    names = z.namelist()
    assert len(names) == len(set(names)) and set(names) == files
    assert required <= files and all(z.read(p) == (extension / p).read_bytes() for p in files)
    excluded = [p for p in files if "fixtures" in Path(p).parts or Path(p).suffix.lower() in audio_suffixes]
    assert not excluded, excluded
    wasm = sorted(p for p in files if p.endswith(".wasm"))
    assert len(wasm) == (0 if selective or component else 2)
    manifest = json.loads(z.read("manifest.json"))
    if preview:
        assert manifest["version"] == {"r5-preview":"0.5.0.1","r5-preview-c":"0.5.0.2","selective-gunshot":"0.6.0.3","fast-preview":"0.7.0.1","component-preview":"0.8.2.4"}[preview]
        assert "preview" in manifest["version_name"]
    if selective:
        assert manifest["default_locale"] == "ko" and "connect-src 'none'" in manifest["content_security_policy"]["extension_pages"]
        assert all(not p.endswith(".tflite") for p in files)
        assert z.read("assets/GUNSHOT-MASK-NOTICE.txt") == (root/"packages/engine/assets/GUNSHOT-MASK-NOTICE.txt").read_bytes()
    assert manifest["manifest_version"] == 3 and manifest["default_locale"] == "ko"
    assert all(z.read(p) for p in ["_locales/ko/messages.json", "_locales/en/messages.json"])
    if component:
        assert not manifest.get("host_permissions") and "connect-src 'none'" in manifest["content_security_policy"]["extension_pages"]
        assert "exact-worker.js" in files
        assert not files.intersection({"fast-peak.js","detector-worker.js","tap.js"})
        assert all(not p.endswith(".tflite") for p in files)
        notice = z.read("assets/COMPONENT-MASK-NOTICE.txt")
        weights = root / "packages/engine/src/component-mask-v3.json"
        assert hashlib.sha256(weights.read_bytes()).hexdigest().encode() in notice
        roster = json.loads((root/"eval/component-preview/training-sources.json").read_text(encoding="utf8"))["roster"]
        required_credits = {(r["title"], r["author"], r["source"], r["license"]) for r in roster}
        credited = {tuple(line.split(" | ")) for line in notice.decode("utf8").splitlines() if " | " in line}
        assert required_credits == credited, f"Model source credits differ: {required_credits ^ credited}"
    if preview == "fast-preview":
        policy = manifest["content_security_policy"]["extension_pages"]
        assert "connect-src 'self'" in policy and "'wasm-unsafe-eval'" in policy and not manifest.get("host_permissions")
        with ZipFile(io.BytesIO(z.read("assets/models/yamnet.tflite"))) as model:
            labels = model.read("yamnet_label_list.txt").decode().splitlines()
        assert len(labels) == 521 and labels == json.loads((root / "apps/extension/src/extra-sounds/labels.json").read_text(encoding="utf8"))
        assert labels[423:425] == ["Fusillade", "Artillery fire"]
report = dict(archive=archive.relative_to(root).as_posix(), bytes=archive.stat().st_size,
              sha256=hashlib.sha256(archive.read_bytes()).hexdigest(), version=manifest["version"],
              manifestVersion=3, permissions=manifest["permissions"], fileCount=len(files),
              wasm=wasm, fixtureAudioCount=len(excluded), allEntriesMatchUnpacked=True, files=sorted(files))
if args.delivered:
    delivered = args.delivered.resolve()
    if delivered.read_bytes() != archive.read_bytes():
        raise ValueError(f"The delivery file differs from the verified build: {delivered.name}")
    report["deliveryFile"] = delivered.name
    report["deliveryByteIdentical"] = True
if component:
    report["modelSHA256"] = hashlib.sha256(weights.read_bytes()).hexdigest()
    report["uniqueCreditedRecordings"] = len(credited)
    report["sourceEntries"] = len(roster)
output.parent.mkdir(exist_ok=True, parents=True)
output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
print(report["bytes"], report["sha256"])
