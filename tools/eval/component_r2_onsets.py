"""Audit training-source onset trimming on local dev audio only."""
import numpy as np
import component_r2_data as data

tr = data.tr


def run():
    training = data.open_banks()["train"]
    results = {}
    for category in ("gunshot", "explosion"):
        rows = []
        for x in training[category]:
            peak = int(np.argmax(np.abs(x)))
            first = data.onset_before_peak(x)
            whole = np.sum(x[first:peak+round(.22*tr.RATE)]**2)+1e-10
            lost = []
            for ms in (1, 7.5, 14):
                cut=max(0, peak-round(ms*tr.RATE/1000))
                lost.append(float(np.sum(x[first:cut]**2)/whole))
            rows.append({"backtrackedMs":(peak-first)*1000/tr.RATE,
                         "fractionDroppedAt1_7p5_14ms":lost})
        lost=np.asarray([r["fractionDroppedAt1_7p5_14ms"] for r in rows])
        times=np.array([r["backtrackedMs"] for r in rows])
        results[category]={"count":len(rows),"dataDerivedMsBeforePeakMedian":float(np.median(times)),
                          "moreThan14msLead":int(np.sum(times>14)),
                          "countMoreThan5percentEnergyDroppedBy7p5msCrop":int(np.sum(lost[:,1]>.05)),
                          "medianLostAt7p5msPercent":float(np.median(lost[:,1])*100),
                          "p90LostAt7p5msPercent":float(np.quantile(lost[:,1],.9)*100),
                          "individual":rows}
    tr.dump(data.EVIDENCE/"training-onsets.json",{"method":"Compare data-derived energy-onset trim against peak minus 1, 7.5 and 14 ms (the 0.8 random trim limits and midpoint). Denominator is original energy from inferred onset to 220 ms after peak. This is a dev generator audit, not annotated acoustic ground truth.","train":results})


if __name__=="__main__":
    run()
