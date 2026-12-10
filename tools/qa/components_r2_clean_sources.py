"""Acquire the registered licensed recordings and decode fixed crops locally."""
import hashlib
import json
import argparse
import subprocess
import tarfile
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT/"eval/components-r2"
WORK = ROOT/"work/components-r2-clean"
PLAN = EVIDENCE/"negative-plan.json"
CAP = 32*1024*1024


def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(2**20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url,path,byte_limit=None):
    if path.exists():return
    headers={"User-Agent":"SelectiveHushAudioEvaluation/1.0 (local research; licensed source retrieval)"}
    if byte_limit:headers["Range"]=f"bytes=0-{byte_limit-1}"
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req,timeout=45) as src:
        if byte_limit and (src.status!=206 or not src.headers.get("Content-Range","").startswith("bytes 0-")):
            raise ValueError("Archive host did not confirm bounded partial download")
        if int(src.headers.get("Content-Length",0))>CAP: raise ValueError(f"Source exceeds 32 MiB {url}")
        temp=path.with_suffix(".partial")
        size=0
        with temp.open("wb") as dst:
            while True:
                chunk=src.read(2**18)
                if not chunk:break
                size+=len(chunk)
                if size>CAP:raise ValueError(f"Source exceeds 32 MiB {url}")
                dst.write(chunk)
        temp.replace(path)

def speech_sources(slot):
    prefix=WORK/("prefix-"+Path(urllib.parse.urlparse(slot["audio"]).path).name)
    # Keep the existing r2 byte-for-byte cache across tool revisions.
    if slot["audio"].endswith("/dev-clean.tar.gz") and (WORK/"dev-clean-prefix.gz").exists():
        prefix=WORK/"dev-clean-prefix.gz"
    fetch(slot["audio"],prefix,24*1024*1024)
    pending=round(50*slot["seconds"])
    readers={}
    used=set()
    with tarfile.open(prefix,mode="r|gz") as archive:
        for member in archive:
            if member.name=="LibriSpeech/SPEAKERS.TXT":
                for line in archive.extractfile(member).read().decode("utf8").splitlines():
                    if line.startswith(";"):continue
                    fields=[s.strip() for s in line.split("|")]
                    if len(fields)==5:readers[fields[0]]=fields[-1]
            if not member.isfile() or not member.name.endswith(".flac"):continue
            ident=Path(member.name).stem
            speaker=ident.split("-")[0]
            if not ident.replace("-","").isdigit() or ident in used:raise ValueError(ident)
            used.add(ident)
            file=WORK/(ident+".flac")
            file.write_bytes(archive.extractfile(member).read())
            info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries","stream=duration_ts,sample_rate","-of","json",str(file)]))["streams"][0]
            samples,rate=int(info["duration_ts"]),int(info["sample_rate"])
            frames=min(pending,int(samples*50/rate))
            if frames<1:continue
            row={**slot,"id":ident,"title":"LibriSpeech dev-clean "+ident,"seconds":frames/50,
                 "sourceMember":member.name,"speakerId":speaker,"readerName":readers.get(speaker),
                 "archivePrefixSha256":digest(prefix),"sourceSha256":digest(file)}
            yield row,file
            pending-=frames
            if pending==0:return
    raise ValueError("24 MiB prefix did not supply the registered number of unique speech frames")


def main(only=None):
    plan=json.loads(PLAN.read_bytes())
    WORK.mkdir(parents=True,exist_ok=True)
    roster=[]
    for row in plan["sources"]:
        if only and row["id"] not in only:continue
        if row["id"]=="librispeech":
            for r,path in speech_sources(row):
                roster.append(decode(r,path,r["audio"]))
            print("speech segments",len(roster),flush=True)
            continue
        url=row["audio"]
        ext=Path(urllib.parse.urlparse(url).path).suffix
        path=WORK/(row["id"]+ext)
        try:
            fetch(url,path)
        except urllib.error.HTTPError as err:
            print("HTTP",err.code,"Retry-After",err.headers.get("Retry-After"),url,flush=True)
            raise
        roster.append(decode(row,path,url))
        print(row["id"],row["seconds"],flush=True)
    result={"planSha256":digest(PLAN),"treatment":"Fixed crop, offline ffmpeg 48 kHz float32 stereo; mono channels duplicated at unity. Local PCM is kept out of Git and extension.",
            "sources":roster}
    destination=WORK/("partial-"+",".join(only)+".json") if only else EVIDENCE/"negative-sources.json"
    destination.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf8")


def decode(row,path,url):
        probe=["ffprobe","-v","error","-show_entries","stream=channels:format=duration",
               "-select_streams","a:0","-of","json",str(path)]
        info=json.loads(subprocess.check_output(probe))
        channels=info["streams"][0]["channels"]
        if channels not in (1,2):raise ValueError((path,channels))
        duration=float(info["format"]["duration"])
        if duration+.02<row["start"]+row["seconds"]:raise ValueError((path,duration))
        out=WORK/(row["id"]+".f32")
        cmd=["ffmpeg","-nostdin","-v","error","-y","-i",str(path),"-ss",str(row["start"]),"-t",str(row["seconds"])]
        if channels==1:cmd+=["-af","pan=stereo|c0=c0|c1=c0"]
        cmd+=["-ar","48000","-ac","2","-f","f32le",str(out)]
        subprocess.run(cmd,check=True)
        if out.stat().st_size!=round(row["seconds"]*48000)*8:raise ValueError((out,out.stat().st_size))
        return {**row,"audio":url,"downloadBytes":path.stat().st_size,"sourceSha256":digest(path),
                "sourceSeconds":duration,"sourceChannels":channels,"float32Stereo48kSha256":digest(out)}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--corpus",choices=("r2","r3"),default="r2")
    p.add_argument("id",nargs="*")
    args=p.parse_args()
    EVIDENCE=ROOT/("eval/components-"+args.corpus)
    WORK=ROOT/("work/components-"+args.corpus+"-clean")
    PLAN=EVIDENCE/"negative-plan.json"
    main(args.id)
