"""Screen physical impact opportunities on the fixed development set before full engine replay."""
import itertools
import json
from pathlib import Path

import numpy as np

FLOORS = [-18, -16, -14]
LOCAL = [12, 18, 24, 27, 90]
HIGH = [9, 12, 15, 18, 90]
LOCAL_FAMILY = [0, 6, 12, 18]
HIGH_FAMILY = [0, 6, 12]
BAND = [12, 15]


def main():
    records = json.loads(Path("work/r4-dev-onsets.json").read_text("utf8"))
    rows = []
    keys = ["at", "family", "impactDbfs", "impactRiseDb", "localRise", "highRise"]
    for row in records:
        if row["frames"]:
            fields = {key: np.array([f[key] for f in row["frames"]]) for key in keys}
            rows.append((row["id"], fields))
    trials = []
    for floor, local, extra, high, delta, band in itertools.product(FLOORS, LOCAL, LOCAL_FAMILY, HIGH, HIGH_FAMILY, BAND):
        negatives = 0
        hits = {"gunshot": 0, "explosion": 0}
        for sound, f in rows:
            context = f["family"] != "other"
            eligible = (f["impactDbfs"] >= floor) & (f["impactRiseDb"] >= band + 6 * context)
            corroborated = (f["localRise"] >= local + extra * context) | (f["highRise"] >= high + delta * context)
            times = f["at"][eligible & corroborated]
            if sound == "negative":
                if len(times):
                    negatives += 1 + int(np.sum(np.diff(times) > 1940))
            elif np.any(times <= 137):
                hits[sound] += 1
        trials.append([floor, local, extra, high, delta, band, negatives, hits["gunshot"], hits["explosion"]])
    result = {"method": "Opportunity screen, prior to production envelope replay. Count incident groups separated by >1940 ms and positives with an eligible frame within 137 ms. 90 dB approximates disabling that corroborating arm. See dev-search.json for actual episodes and endpoints.",
              "columns": ["bandFloor", "localRise", "localFamilyExtra", "highRise", "highFamilyExtra", "bandRise", "negativeGroups", "gunshot", "explosion"],
              "trials": trials}
    Path("eval/r4/dev-acoustic-screen.json").write_text(json.dumps(result, separators=(",", ":")) + "\n", "utf8")


if __name__ == "__main__":
    main()
