"""Make two optional, identical-speech reference clips for the blind-listening guide."""
from array import array
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import wave

root = Path(__file__).resolve().parents[2]
out = root / "fixtures/r5-listening-examples"
out.mkdir(exist_ok=True)
tone = subprocess.check_output(["ffmpeg","-v","error","-f","lavfi","-i",
    "flite=text=They said there was a gunshot in the story. Then they walked home together.",
    "-ar","16000","-ac","1","-f","s16le","pipe:1"])
speech = array("h",tone)
factor = 3200 / max(abs(v) for v in speech)
speech = array("h",(round(v*factor) for v in speech))
sources = json.loads((root/"fixtures/r4-dev/positive-sources.json").read_text(encoding="utf8"))
record = next(r for r in sources if r["file"] == "audio/gunshot-233318.wav")
source = root/"fixtures/r4-dev"/record["file"]
assert sha256(source.read_bytes()).hexdigest() == record["sha256"]
with wave.open(str(source),"rb") as w:
    w.setpos(round(record["onsetMs"]*16))
    effect = array("h", w.readframes(round((record["offsetMs"]-record["onsetMs"])*16)))
start = 35040  # 2.19 s
if len(speech) < start+len(effect):
    speech.extend([0]*(start+len(effect)-len(speech)))
mixed = array("h",speech)
factor = 4600 / max(abs(x) for x in effect)
for i, x in enumerate(effect,start):
    mixed[i] += round(x*factor)
rows = []
for name, data in [("speech-only.wav",speech),("speech-and-gunshot.wav",mixed)]:
    file = out/name
    with wave.open(str(file),"wb") as w:
        w.setparams((1,2,16000,0,"NONE",""))
        w.writeframes(data.tobytes())
    rows.append(dict(file=name,sha256=sha256(file.read_bytes()).hexdigest(),
                     speech="Procedural English speech synthesized locally with Flite.",shot=name.startswith("speech-and")))
print(json.dumps(dict(files=rows,source=record["source"],author=record["author"],license=record["license"],
                      shotStartMs=2190,shotEndMs=2190+len(effect)/16),ensure_ascii=True))
