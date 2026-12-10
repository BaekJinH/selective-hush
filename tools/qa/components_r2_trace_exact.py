"""Replay frozen exact matching on captured dry samples; report only verified explanations."""
import json
import io
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

import numpy as np
from scipy.io import wavfile

from components_r2_inputs import OUT, ROOT, WORK
from layered_stems import digest


def main():
    records = []
    revision="8fec8e8fcca6eb5195ad4b22803d05121f1a0b8b"
    engine=WORK/"forensic-source"/revision
    paths=["packages/engine/src/repeated-sound.ts","apps/extension/src/component-reference/exact.ts"]
    archive=subprocess.check_output(["git","archive","--format=zip",revision,*paths],cwd=ROOT)
    with ZipFile(io.BytesIO(archive)) as frozen:
        for path in paths:
            (engine/path).parent.mkdir(parents=True,exist_ok=True)
            (engine/path).write_bytes(frozen.read(path))
    for tag in ("burst", "artillery"):
        receipt = json.loads((OUT / f"reference-{tag}-captures.json").read_bytes())
        manifest = json.loads((OUT / f"reference-{tag}-inputs.json").read_bytes())
        cases = {c["name"]: c for c in manifest["cases"]}
        filename = WORK / f"reference-{tag}.wav"
        assert digest(filename) == manifest["referenceSha256"]
        rate, reference = wavfile.read(filename)
        assert rate == 48000 and reference.dtype == np.int16
        for case in receipt["captures"]:
            last = case["takes"][-1]
            if last["registration"]["correlation"] < .98:
                continue
            with tempfile.TemporaryDirectory(dir=WORK) as tmp:
                folder = Path(tmp)
                source = WORK / "capture" / f"reference-{tag}" / last["file"]
                assert digest(source) == last["sha256"]
                with np.load(source) as f:
                    dry, wet, preroll = (f[name] for name in ("dry", "wet", "dryPreroll"))
                    start = int(f["inputStartFrame"])
                    delay = case["delaySamples"]
                padding = (start - len(preroll)) % 64
                raw = np.concatenate([np.zeros(padding), preroll, dry, np.zeros(delay)])
                raw.astype("<f4").tofile(folder / "input.f32")
                (reference.astype("f") / 32768).tofile(folder / "ref.f32")
                proc = subprocess.run(["node", "tools/qa/components_r2_trace_exact.mjs", str(folder),
                                       str(delay), str(len(preroll)+padding), str(engine)], cwd=ROOT,
                                      capture_output=True, text=True, check=True)
                row = json.loads(proc.stdout)
                estimated = np.fromfile(folder / "res.f32", "<f4")[:len(wet)]
                actual = dry-wet
                norm = max(np.linalg.norm(actual), 1e-12)
                error = 20*np.log10(max(np.linalg.norm(estimated-actual), 1e-15)/norm)
                row.update(scene=case["scene"], reference=tag, residualReproductionDb=float(error),
                           expectedStartsSamples=[round(e["start"]*rate)+row["trim"]
                            for e in cases[case["scene"]]["events"] if e["class"]==manifest["knownClass"]])
                records.append(row)
    (OUT / "exact-trace.json").write_text(json.dumps(records, indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
