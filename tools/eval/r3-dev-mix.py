"""Create deterministic, unpublished stress mixes from dev sources only."""
import argparse
import csv
import hashlib
import json
import wave
from pathlib import Path
import numpy as np

DEV = Path("fixtures/dev")
OUT = Path("work/r3-dev-beds")
TRANSIENT = {"scream", "gunshot", "explosion", "glass_break"}
RATE = 16000


def read(root, file):
    with wave.open(str(root / file)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, RATE)
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32768


def main(dev=DEV, out=OUT):
    rows = list(csv.DictReader((dev / "labels.csv").open(encoding="utf8")))
    beds = [(r["file"], read(dev, r["file"])) for r in rows if r["class"] == "negative"]
    positives = [r for r in rows if r["class"] in TRANSIENT]
    (out / "audio").mkdir(exist_ok=True, parents=True)
    credits = []
    for i, label in enumerate(positives):
        sample = read(dev, label["file"])
        start = int(float(label["onsetMs"]) * 16)
        end = min(start + 1600, int(float(label["offsetMs"]) * 16))
        blocks = sample[start:end][:((end-start)//160)*160].reshape(-1, 160)
        foreground = np.percentile(np.sqrt(np.mean(blocks**2, axis=1)), 90)
        source, stream = beds[(7*i) % len(beds)]
        # Pick a reproducible non-silent second before this foreground, independently of model outputs.
        first = (1 + i*73) % 48
        for delta in range(48):
            skip = ((first + delta) % 48) * RATE
            bed = np.resize(stream[skip:], len(sample))
            ambient = np.sqrt(np.mean(bed[start-RATE:start]**2))
            if ambient >= .004:
                break
        else:
            raise ValueError("Could not find active dev bed")
        multiplier = foreground / (ambient * 10**(9/20))
        mix = sample + bed * multiplier
        peak_divisor = max(1, np.max(abs(mix))/.999)
        pcm = np.round(mix/peak_divisor*32767).astype("<i2")
        with wave.open(str(out / label["file"]), "wb") as w:
            w.setparams((1, 2, RATE, 0, "NONE", ""))
            w.writeframes(pcm.tobytes())
        credits.append(dict(file=label["file"],bed=source,bedOffsetMs=skip/16,bedMultiplier=multiplier,peakDivisor=peak_divisor,
                            foregroundP90StartDbfs=20*np.log10(max(foreground,1e-12)),bedPreOnsetRmsDbfs=20*np.log10(ambient*multiplier/peak_divisor),
                            sha256=hashlib.sha256((out/label["file"]).read_bytes()).hexdigest()))
    with (out / "labels.csv").open("w", newline="", encoding="utf8") as f:
        writer=csv.DictWriter(f, fieldnames=list(rows[0]));writer.writeheader();writer.writerows(positives)
    (out / "mixes.json").write_text(json.dumps(credits,indent=2)+"\n",encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r4",action="store_true",help="Use only r4 development recordings")
    if parser.parse_args().r4:
        main(Path("fixtures/r4-dev"), Path("work/r4-dev-beds"))
    else:
        main()
