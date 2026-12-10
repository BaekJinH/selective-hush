"""Preregister a source-disjoint native playback comparison for a frozen runtime revision."""
import argparse
import asyncio
import concurrent.futures
import hashlib
import json
import urllib.request
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.io import wavfile

import component_chrome
from component_score import estimate, power_ratio, write_audio
from components_r2_inputs import ROOT, REVISION, historical_sources
from layered_p90 import shifted_reference
from layered_stems import RATE, decode, digest, json_write, taper

WORK = ROOT / "work/components-rt-listen"
OUT = ROOT / "eval/components-rt/listen"
MANIFEST = OUT / "inputs.json"
HISTORY = "00f6bd4"
INPUT_SHA = "c6b4816bf28a2be6e43fd23a6147a3ce2292cc09ff3fc3f739f56c439bbeacf4"
SOURCES = {
    "51055": ("eval", "gunshot"), "14742": ("dev", "explosion"), "19778": ("dev", "fragment"),
    "97834": ("dev", "speech"), "368068": ("dev", "music"),
}
# Fixed dry-source crops and mix. Identical lower-level source copies are interleaved with a firework.
EFFECTS = {"gunshot": (.42, .095, 0), "explosion": (.65, .115, .102), "fragment": (.32, .075, .021)}
TIMES = (.55, 1.63, 2.75)
PROFILES = {
    "original": ([], ["mix"], "unselected"),
    "default": ([], ["mix", "absent"], "reduce"),
    "gun": (["gunshot"], ["mix", "gun-alone", "absent"], "unselected"),
    "gun-metal": (["gunshot", "fragment"], ["mix", "gun-alone", "metal-alone", "absent"], "unselected"),
}


def prepare(acquire):
    (WORK / "originals").mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    prior_ids, prior_authors, prior_hashes = historical_sources(HISTORY, extra=[
        "eval/components-r2/inputs.json", "eval/components-r3/inputs.json"])
    paths = {"dev": "dev/info.json", "eval": "eval_clips_info_FSD50K.json"}
    meta = {k: json.loads((ROOT / "tools/eval/.cache" / v).read_bytes()) for k, v in paths.items()}
    rows = {}
    for ident, (part, role) in SOURCES.items():
        row = meta[part][ident]
        assert ident not in prior_ids and row["uploader"].casefold().strip() not in prior_authors
        assert "/by/" in row["license"] or "/zero/" in row["license"]
        rows[ident] = dict(role=role, author=row["uploader"], title=row["title"],
            source=f"https://freesound.org/s/{ident}/", license=row["license"].replace("http:", "https:"),
            download=f"https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/{REVISION}/clips/{part}/{ident}.wav")
    def materialize(item):
        ident, row = item
        path = WORK / "originals" / (ident + ".wav")
        if not path.exists():
            if not acquire:
                raise FileNotFoundError(path)
            with urllib.request.urlopen(urllib.request.Request(row["download"], headers={
                    "User-Agent": "SelectiveHush-release-verification/1.0"}), timeout=60) as response:
                data = response.read(20_000_001)
            assert len(data) <= 20_000_000 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
            path.write_bytes(data)
        row["sha256"] = digest(path)
        row["localOriginal"] = path.relative_to(ROOT).as_posix()
        assert row["sha256"] not in prior_hashes
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as threads:
        list(threads.map(materialize, rows.items()))
    assert len(set(row["sha256"] for row in rows.values())) == len(rows)
    n = 4 * RATE
    parts, events, refs = {}, [], {}
    for ident, row in rows.items():
        pcm = decode(ROOT / row["localOriginal"], row["sha256"])
        role = row["role"]
        row["originalFrames48k"] = len(pcm)
        if role in EFFECTS:
            duration, peak, offset = EFFECTS[role]
            # Determine the first strong dry attack independently of model behavior.
            width = RATE // 200
            block = np.sqrt(np.mean(pcm[:len(pcm)//width*width].reshape(-1, width)**2, axis=1))
            first = int(np.flatnonzero(block >= block.max()*10**(-12/20))[0])
            lead = first
            while lead > 0 and first-lead < 8 and block[lead-1] > block.max()*10**(-25/20):
                lead -= 1
            at = max(0, (lead-1)*width)
            leading = pcm[at:(first+1)*width]
            at += int(np.flatnonzero(abs(leading) > .015*np.max(abs(leading)))[0])
            clip = taper(pcm[at:at+round(duration*RATE)].copy(), .15)
            clip = clip * (peak / np.max(np.abs(clip)))
            row.update(cropStart48k=at, cropFrames=len(clip), clipPeak=peak)
            out = np.zeros(n)
            for i, start in enumerate(TIMES):
                s = round((start+offset)*RATE)
                out[s:s+len(clip)] += clip
                events.append(dict(role=role, sourceId=ident, repeat=i+1, start=s/RATE, end=(s+len(clip))/RATE))
            parts[role] = out
            if role in ("gunshot", "fragment"):
                path = WORK / (role+"-reference.wav")
                write_audio(path, clip)
                refs[role] = dict(file=path.name, sha256=digest(path), frames=len(clip))
        else:
            peak = .20 if role == "speech" else .14
            if len(pcm) >= n:
                at = (len(pcm)-n)//2
                clip = pcm[at:at+n].copy()
            else:
                at = 0
                blend = min(round(.015*RATE), len(pcm)//4)
                clip = pcm.copy()
                while len(clip) < n:
                    f = np.linspace(0, 1, blend)
                    clip = np.concatenate((clip[:-blend], clip[-blend:]*(1-f)+pcm[:blend]*f, pcm[blend:]))
                clip = clip[:n].copy()
            clip = taper(clip, 5)
            parts[role] = clip * (peak / np.max(np.abs(clip)))
            row.update(cropStart48k=at, cropFrames=n, clipPeak=peak)
    cases = []
    for name, roles in {"mix": list(parts), "absent": ["speech", "music", "explosion"],
            "gun-alone": ["gunshot"], "metal-alone": ["fragment"]}.items():
        selected = {r: parts[r] for r in roles}
        path = WORK / (name+".wav")
        total = sum(selected.values())
        write_audio(path, total)
        np.savez(WORK/(name+".npz"), **selected)
        cases.append(dict(name=name, inputSha256=digest(path), roles=roles, durationSec=4,
            events=[e for e in events if e["role"] in roles], peak=float(np.max(np.abs(total)))))
    plan = dict(sources=rows, sourceRevision=REVISION, cases=cases, profiles=PROFILES, references=refs,
        priorSourceAudit=dict(revision=HISTORY, priorIds=len(prior_ids), priorAuthors=len(prior_authors),
            priorDigests=len(prior_hashes), sameIds=0, sameDeclaredAuthors=0, sameSourceBytes=0, previousPcmOpened=0),
        rate=RATE, measures=dict(dryRegistrationCorrelationMin=.98, alignedStemReconstructionMaxDb=-18,
            acceptedRetry="One retry only for failed dry registration. All attempts are kept.",
            whole="On selected-active intervals, sum of signed aligned selected sources sets the denominator. Wet minus (dry minus requested removed waveform) counts both remaining target and collateral changes.",
            first="Per selected event, the first 20 ms after the registered placement. Same ideal and within-window removed-source denominator.",
            controls="Report actual wet/dry waveform ratio, wet-minus-dry error and largest sample change. Absent exact-reference controls contain speech, music and the independent firework. Generic selects the firework on that same control.",
            selected="Default gunshot, explosion and fragment each at 15%. Exact modes mute the registered source(s) with all built-ins at unity. Original uses all controls at unity.",
            export="Real paired tabCapture dry and post-separator output, common original level, joins separated by 650 ms silence."))
    json_write(MANIFEST, plan)
    for profile, (_, names, mode) in PROFILES.items():
        json_write(OUT / (profile+"-inputs.json"), dict(frozenInput=digest(MANIFEST),
            cases=[dict(c, modes=[mode]) for c in cases if c["name"] in names]))
    print(digest(MANIFEST), flush=True)


async def capture(args):
    assert digest(MANIFEST) == INPUT_SHA and digest(args.archive) == args.sha256
    master = json.loads(MANIFEST.read_bytes())
    with ZipFile(args.archive) as archive:
        packaged_worker = "exact-worker.js" in archive.namelist()
    for label, (roles, _, mode) in PROFILES.items():
        existing = OUT / (label+"-captures.json")
        if args.resume and existing.exists():
            saved = json.loads(existing.read_bytes())
            assert saved["sha256"] == args.sha256 and saved["inputManifestSha256"] == digest(OUT/(label+"-inputs.json"))
            captured = {r["scene"] for r in saved["captures"] if r["mode"] == mode}
            if captured == set(PROFILES[label][1]):
                continue
            if saved.get("profileSetup", {}).get("supported") is False:
                forensic = OUT / (label+"-initial-import.json")
                if not forensic.exists():
                    forensic.write_bytes(existing.read_bytes())
        tab_id, runtime = None, []
        async def configure(ctx, sw, target):
            nonlocal tab_id
            active = await sw.evaluate("chrome.tabCapture.getCapturedTabs()")
            assert len(active) == 1 and active[0]["status"] == "active"
            tab_id = active[0]["tabId"]
            if not roles:
                return {"references": []}
            summaries = []
            for number, role in enumerate(roles, start=1):
                entry = master["references"][role]
                path = WORK / entry["file"]
                assert digest(path) == entry["sha256"]
                page = await ctx.new_page()
                await page.goto(await sw.evaluate("chrome.runtime.getURL('reference-editor.html#ko')"))
                await page.locator("#ref-file").set_input_files(str(path))
                await page.locator("#ref-name").fill(role)
                await page.locator("#ref-exact").check()
                await page.locator("#ref-submit").click()
                await page.wait_for_function("""async n=>((await chrome.storage.local.get('componentReferences'))
                    .componentReferences?.length===n)||(!document.querySelector('#ref-submit').disabled &&
                    !!document.querySelector('#status').textContent)""", arg=number)
                records = await sw.evaluate("""async()=>{const a=(await chrome.storage.local.get('componentReferences'))
                    .componentReferences??[];await chrome.storage.local.set({componentReferences:a.map(r=>({...r,level:0}))});
                    return await Promise.all(a.map(async r=>{const pcm=Uint8Array.from(atob(r.exact.pcm16),s=>s.charCodeAt(0)),
                      h=new Uint8Array(await crypto.subtle.digest('SHA-256',pcm));return {name:r.name,enabled:r.enabled,
                      level:0,samples:r.exact.samples,storedPcm16Sha256:Array.from(h,x=>x.toString(16).padStart(2,'0')).join('')};}));}""")
                if len(records) != number:
                    reason = await page.locator("#status").inner_text()
                    await page.close()
                    await target.bring_to_front()
                    return dict(supported=False, failedRole=role, references=records, reason=reason)
                rate, clip = wavfile.read(path)
                assert rate == RATE and len(clip) == entry["frames"]
                # Chrome maps the positive and negative PCM16 endpoints to +1 and -1 respectively.
                raw = np.where(clip >= 0, clip.astype(float)/32767, clip.astype(float)/32768)
                peak = np.max(np.abs(raw))
                trim = int(np.flatnonzero(abs(raw) >= .003*peak)[0])
                encoded = np.floor((raw[trim:]/peak)*32767 + .5).astype("<i2").tobytes()
                current = records[-1]
                current["editorTrimFrames"] = trim
                current["expectedStoredPcm16Sha256"] = hashlib.sha256(encoded).hexdigest()
                summaries.append(current)
                if not (current["enabled"] and current["name"] == role and current["samples"] == len(raw)-trim
                        and current["storedPcm16Sha256"] == current["expectedStoredPcm16Sha256"]):
                    await page.close()
                    await target.bring_to_front()
                    return dict(supported=False, failedRole=role, references=summaries,
                        reason="Stored waveform differs from the independently normalized PCM16 of the registered WAV.")
                await page.close()
            await target.bring_to_front()
            await asyncio.sleep(.6)
            return {"supported": True, "references": summaries}
        subplan = OUT / (label+"-inputs.json")
        assert json.loads(subplan.read_bytes())["frozenInput"] == INPUT_SHA
        record = component_chrome.record_case
        async def observe(page, off, row, *values, **flags):
            async def metrics():
                message = await off.js(f"chrome.runtime.sendMessage({{dest:'sw',type:'read',tabId:{tab_id}}})")
                state = message["value"]["status"]
                return {"counters": state.get("exactWorker"), "error": state.get("exactWorkerError")}
            before = await metrics()
            result = await record(page, off, row, *values, **flags)
            after = await metrics()
            runtime.append(dict(scene=row["name"], before=before, after=after,
                window="Includes the player's .25s lead and .45s observer tail. Meter counters refresh at 8 Hz."))
            json_write(OUT/"worker-timing.json", dict(archiveSha256=args.sha256, samples=runtime))
            return result
        try:
            if packaged_worker and len(roles) >= 2:
                component_chrome.record_case = observe
            await component_chrome.run(args, manifest=subplan, manifest_sha=digest(subplan), working_dir=WORK,
                evidence_dir=OUT, archive_label=label, modes={mode}, setup_profile=configure)
        finally:
            component_chrome.record_case = record


def score(archive_sha):
    assert digest(MANIFEST) == INPUT_SHA
    master = json.loads(MANIFEST.read_bytes())
    cases = {c["name"]: c for c in master["cases"]}
    results, tracks = [], {}
    for label, (roles, _, mode) in PROFILES.items():
        receipt = json.loads((OUT / (label+"-captures.json")).read_bytes())
        assert receipt["sha256"] == archive_sha and receipt["inputManifestSha256"] == digest(OUT/(label+"-inputs.json"))
        if receipt.get("profileSetup", {}).get("supported") is False:
            results.append(dict(profile=label, accepted=False, registrationError=receipt["profileSetup"]))
            continue
        selected = ({"gunshot": .15, "explosion": .15, "fragment": .15} if label == "default"
                    else {r: 0 for r in roles})
        for record in receipt["captures"]:
            name = record["scene"]
            assert record["mode"] == mode
            source = cases[name]
            take = record["takes"][-1]
            path = WORK/"capture"/label/take["file"]
            assert digest(path) == take["sha256"]
            reg = take["registration"]
            row = dict(profile=label, scene=name, accepted=False, dryCorrelation=reg["correlation"],
                attempts=len(record["takes"]), dryClock="48k mono", latencySamples=record["delaySamples"])
            results.append(row)
            if reg["correlation"] < .98:
                continue
            with np.load(path) as cap:
                dry, wet = cap["dry"].astype(float), cap["wet"].astype(float)
            with np.load(WORK/(name+".npz")) as saved:
                stems = {k: shifted_reference(saved[k], reg["centers"], reg["offsets"]) for k in saved.files}
            reconstructed = sum(stems.values())
            assert len(dry) == len(wet) == RATE*4
            row["dryStemReconstructionDb"] = power_ratio(dry-reconstructed, dry)
            if row["dryStemReconstructionDb"] > -18:
                continue
            row["accepted"] = True
            if name == "mix":
                tracks[label] = dry if label == "original" else wet
            row.update(wetMinusDryDb=power_ratio(wet-dry, dry), wetGainDb=power_ratio(wet, dry),
                maxAbsWetMinusDry=float(np.max(np.abs(wet-dry))))
            clock = np.arange(len(dry))
            position = clock-np.interp(clock, reg["centers"], reg["offsets"])
            events = [e for e in source["events"] if e["role"] in selected]
            active = np.zeros(len(dry), dtype=bool)
            desired_removal = np.zeros(len(dry))
            for r, level in selected.items():
                if r in stems:
                    desired_removal += (1-level)*stems[r]
            desired = dry-desired_removal
            error = wet-desired
            first = []
            for e in events:
                i = round(e["start"]*RATE)
                active |= (position >= i) & (position < round(e["end"]*RATE))
                band = (position >= i) & (position < i + RATE//50)
                first.append(dict(repeat=e["repeat"], role=e["role"],
                    signedErrorDb=power_ratio(error[band], desired_removal[band])))
            row.update(expectedRemoval=selected, first20Ms=first,
                wholeWaveformErrorVsIdealDb=power_ratio(error, dry),
                noTargetWetChangeDb=power_ratio((wet-dry)[~active], dry[~active]))
            if events:
                row["combinedResidualAndCollateralDb"] = power_ratio(error[active], desired_removal[active])
                literal_ideal = reconstructed-desired_removal
                row["wetMinusLiteralStemsToRemovedDb"] = power_ratio((wet-literal_ideal)[active], desired_removal[active])
                row["jointSourceProjection"] = estimate(dry, wet, stems, active, selected)
            if first:
                row["medianFirst20MsDb"] = float(np.median([x["signedErrorDb"] for x in first]))
    filenames = {}
    for profile, x in tracks.items():
        path = OUT / (profile+".wav")
        write_audio(path, x)
        filenames[profile] = dict(file=path.name, sha256=digest(path))
    if all(p in tracks for p in PROFILES):
        joined = []
        for level, x in ((p, tracks[p]) for p in PROFILES):
            if joined:
                joined.append(np.zeros(round(.65*RATE)))
            joined.append(x)
        path = OUT/"comparison.wav"
        write_audio(path, np.concatenate(joined))
        filenames["comparison"] = dict(file=path.name, sha256=digest(path), durationSec=17.95,
            starts=dict(zip(PROFILES, (0, 4.65, 9.30, 13.95))))
    json_write(OUT/"results.json", dict(archiveSha256=archive_sha, frozenInput=INPUT_SHA, rows=results,
        audio=filenames, notes="All dB ratios use signed time-domain waveform subtraction, before norm. Higher absolute residual or collateral increases error. Source projections assume one coherent gain per active stem; the joint signed waveform comparison also counts unexplained processing."))
    print([(r["profile"],r.get("scene"),r.get("combinedResidualAndCollateralDb"),
            r.get("medianFirst20MsDb"),r.get("wetGainDb")) for r in results])


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("operation", choices=["prepare", "capture", "score"])
    ap.add_argument("--acquire", action="store_true")
    ap.add_argument("--archive", type=Path); ap.add_argument("--sha256"); ap.add_argument("--browser")
    ap.add_argument("--resume", action="store_true")
    args=ap.parse_args()
    if args.operation=="prepare":
        prepare(args.acquire)
        assert digest(MANIFEST) == INPUT_SHA
    elif args.operation=="capture":
        args.legacy=False
        asyncio.run(capture(args))
    else:
        score(args.sha256)
