"""Record only the named YouTube tab and its real extension action popup in a disposable profile."""
import argparse
import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import time
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

from fast_live import STATE, VIDEO_ID
from film import browser_window, native_toolbar, overlay_text, pin_in_test_profile
from sites import Attached

ROOT = Path(__file__).resolve().parents[2]
LISTEN = ROOT / 'eval/components-rt/listen'
MEDIA = ROOT / 'work/components-rt-listen'
FALLBACK = 'ovLaeI7L8zk'
VIEW = (960, 590)
DURATION = 30
POPUP = """(()=>({state:document.querySelector('#state')?.textContent || '',
 checked:document.querySelector('#toggle')?.getAttribute('aria-checked'),
 overlay:document.querySelector('#overlay')?.checked,scroll:scrollY,viewHeight:innerHeight,
 reference:[...document.querySelectorAll('.reference-row')].map(r=>({
 name:r.querySelector('label')?.innerText.trim(),enabled:r.querySelector('input')?.checked,
 gain:r.querySelector('select')?.value})),classCounterPresent:!!document.querySelector('#session-counts'),
 error:document.querySelector('#error:not([hidden])')?.textContent || ''}))()"""
def put_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n',encoding='utf8')
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def picture(raw):
    return Image.open(io.BytesIO(base64.b64decode(raw['data']))).convert('RGB')
def utc():
    return datetime.now(timezone.utc).isoformat()

async def panel_target(root, sw, extension_id):
    url = 'chrome-extension://'+extension_id+'/popup.html'
    for i in range(28):
        targets = (await root.send('Target.getTargets'))['targetInfos']
        match = next((item for item in targets if item['url']==url),None)
        if match:
            attached = Attached(root)
            await attached.attach(match['targetId'])
            await attached.send('Page.enable',{})
            return attached
        if i in (2,12): await sw.evaluate('()=>chrome.action.openPopup()')
        await asyncio.sleep(.15)
    raise RuntimeError('No native toolbar action popup target')

async def import_reference(ctx,sw,target,filename):
    editor = await ctx.new_page()
    await editor.goto(await sw.evaluate("chrome.runtime.getURL('reference-editor.html#ko')"))
    await editor.locator('#ref-file').set_input_files(str(filename))
    await editor.locator('#ref-name').fill('녹음 예시 · 총성')
    await editor.locator('#ref-exact').check()
    await editor.locator('#ref-submit').click()
    await editor.wait_for_function("async()=>((await chrome.storage.local.get('componentReferences')).componentReferences||[]).length===1",timeout=14000)
    # Preset the same 0% user-selectable endpoint as the adjacent listening comparison.
    result = await sw.evaluate("""async()=>{const {componentReferences:r}=await chrome.storage.local.get('componentReferences');
      r[0].level=0;await chrome.storage.local.set({componentReferences:r,componentLevels:{},lang:'ko',settings:{overlay:true}});
      return {name:r[0].name,enabled:r[0].enabled,level:r[0].level,storedMonoFrames:r[0].exact?.samples};}""")
    await editor.close()
    await target.bring_to_front()
    return result

async def setup_mix(page):
    await page.evaluate("""async b=>{const c=new AudioContext({sampleRate:48000}); await c.resume();
      const bytes=Uint8Array.from(atob(b),v=>v.charCodeAt(0));const sound=await c.decodeAudioData(bytes.buffer);
      const n=c.createBufferSource();n.buffer=sound;n.loop=true;n.connect(c.destination);
      globalThis.qaFilmMix={c,n};}""",base64.b64encode((MEDIA/'mix.wav').read_bytes()).decode('ascii'))

def make_frame(page,popup,toolbar,row,kind):
    canvas = Image.new('RGB',(1344,858),'#131b1e')
    draw = ImageDraw.Draw(canvas)
    face = 'C:/Windows/Fonts/malgun.ttf'
    font = ImageFont.truetype(face,18)
    small = ImageFont.truetype(face,15)
    if toolbar is not None:
        toolbar.thumbnail((1344,87))
        canvas.paste(toolbar,(0,0))
    else:
        draw.text((14,27),'전용 Chrome 창의 도구 모음 화면을 읽을 수 없음',font=font,fill='white')
    label = '사용자 지정 YouTube 영상' if kind=='requested' else '대체 YouTube 영상'
    draw.text((14,93),label+' + 허가된 비교 음원',font=font,fill='#e7efe9')
    draw.text((974,93),'실제 확장 프로그램 팝업',font=font,fill='#e7efe9')
    page.thumbnail(VIEW)
    canvas.paste(page,(0,130))
    popup.thumbnail((372,620))
    canvas.paste(popup,(970,130))
    draw.text((14,757),f"촬영 {row['at']:.1f}초    영상 {row['video']['time'] or 0:.1f}초    팝업 상태  {row['panel']['state']}    도구 모음 배지  {row['badge']['text'] or '없음'}",font=font,fill='#e7efe9')
    draw.text((14,790),'이 영상은 무음입니다. 등록한 총성 예시를 0%로 설정했습니다. 음원 비교는 별도의 라이선스 음원으로 들을 수 있습니다.',font=small,fill='#d7e8df')
    draw.text((14,818),'아래 설명은 촬영 정보이며, 위 화면과 팝업은 실제 Chrome에서 캡처했습니다.',font=small,fill='#b1c4bd')
    return canvas

def encode(folder,frames,output):
    lines = ['ffconcat version 1.0']
    for i,(stamp,file) in enumerate(frames):
        next_time = frames[i+1][0] if i+1<len(frames) else DURATION
        lines += ["file '"+file.name+"'",f"duration {max(.001,next_time-stamp):.6f}"]
    lines += ["file '"+frames[-1][1].name+"'"]
    concat=folder/'frames.ffconcat'
    concat.write_text('\n'.join(lines)+'\n',encoding='ascii')
    subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-f','concat','-safe','1','-i',concat.name,
        '-an','-t',str(DURATION),'-vf','fps=20,tpad=stop_mode=clone:stop_duration=1','-threads','2',
        '-c:v','libx264','-pix_fmt','yuv420p','-crf','22','-preset','veryfast','-movflags','+faststart',str(output.resolve())],check=True,cwd=folder)
    stats=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_entries',
        'stream=codec_type,codec_name,width,height,nb_read_frames,r_frame_rate,duration','-show_format','-of','json',str(output)]))
    streams=stats['streams']
    assert len(streams)==1 and streams[0]['codec_type']=='video' and int(streams[0]['nb_read_frames'])==600
    assert streams[0]['width']==1344 and streams[0]['height']==858 and float(streams[0]['duration'])==DURATION
    return {'sha256':sha(output),'bytes':output.stat().st_size,**streams[0]}

async def record(a,pw,tmp,out,video_id,kind):
    capture=out/kind
    capture.mkdir()
    ext=tmp/'extension'
    profile=tmp/'profile'
    profile.mkdir()
    result={'utcStarted':utc(),'requestedSource':kind,'videoId':video_id,'rows':[],'complete':False}
    pinned=pin_in_test_profile(profile,ext.resolve())
    ctx=await pw.chromium.launch_persistent_context(str(profile),executable_path=a.browser,headless=False,
        ignore_default_args=['--disable-extensions','--mute-audio'],viewport={'width':VIEW[0],'height':VIEW[1]},locale='ko-KR',
        args=['--window-size=1100,765','--window-position=30,30','--lang=ko-KR','--enable-unsafe-extension-debugging',
            '--autoplay-policy=no-user-gesture-required','--disable-background-timer-throttling',
            '--disable-renderer-backgrounding','--force-device-scale-factor=1','--disable-gpu','--disable-direct-composition'])
    try:
        root=await ctx.browser.new_browser_cdp_session()
        loaded=await root.send('Extensions.loadUnpacked',{'path':str(ext.resolve())})
        sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
        ext_id=loaded['id']
        result.update(browser=ctx.browser.version,extensionId=ext_id,intendedPinned=pinned==ext_id)
        page=ctx.pages[0]
        result['registration']=await import_reference(ctx,sw,page,MEDIA/'gunshot-reference.wav')
        await page.goto('<third-party-video-url-removed>'+video_id,wait_until='domcontentloaded',timeout=40000)
        await page.wait_for_function("id=>document.querySelector('#movie_player')?.getVideoData?.()?.video_id===id && document.querySelector('video')?.readyState>=2",arg=video_id,timeout=22000)
        await page.evaluate("()=>{const v=document.querySelector('video');v.pause();v.muted=false;v.volume=.22;}")
        await setup_mix(page)
        c=await ctx.new_cdp_session(page)
        tabs=(await root.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
        target=next(t['targetId'] for t in tabs if t['url']==page.url)
        await root.send('Extensions.triggerAction',{'id':ext_id,'targetId':target})
        panel=await panel_target(root,sw,ext_id)
        tid=None
        for _ in range(48):
            tid=await sw.evaluate("async()=>(await chrome.tabCapture.getCapturedTabs()).find(t=>t.status==='active')?.tabId")
            if tid is not None and (await panel.js(POPUP))['checked']=='true':break
            await asyncio.sleep(.15)
        if tid is None:raise RuntimeError('Tab capture did not activate')
        async def status():
            rpc=await sw.evaluate("async id=>await chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})",tid)
            return rpc['value']
        # Graph startup and the popup's first storage read complete independently.
        for _ in range(45):
            graph,popup=await asyncio.gather(status(),panel.js(POPUP))
            result['before'],result['beforePanel']=graph,popup
            if graph.get('error'):raise RuntimeError('Audio graph setup failed: '+str(graph['error']))
            if graph.get('ready') and popup['checked']=='true' and popup['reference']:break
            await asyncio.sleep(.15)
        assert result['beforePanel']['reference'][0]['gain']=='0',result['beforePanel']
        assert result['before']['ready'] and all(l==1 for l in result['before']['levels'].values()),result['before']
        hwnd=browser_window(profile)
        result['nativeWindowIdentified']=bool(hwnd)
        result['actionPinned']=await sw.evaluate("async()=>(await chrome.action.getUserSettings()).isOnToolbar")
        result['initialVideo']=await page.evaluate(STATE)
        await page.evaluate("""async()=>{const v=document.querySelector('video');v.currentTime=0;
          if(v.seeking)await Promise.race([new Promise(r=>v.addEventListener('seeked',r,{once:true})),new Promise(r=>setTimeout(r,2800))]);
          await v.play();qaFilmMix.n.start();globalThis.qaFilmMixStart=qaFilmMix.c.currentTime;}""")
        result['begin']=await page.evaluate(STATE)
        assert result['begin']['id']==video_id and not result['begin']['paused']
        start=time.monotonic()
        frames=[];best=-1;scroll=0;previous=result['begin']['time'];last_tick=None
        while True:
            tick=time.monotonic()-start
            if tick>=DURATION and len(frames)>1:break
            if tick>11 and scroll==0:
                await panel.js("document.querySelector('#component-references')?.scrollIntoView({block:'center'})");scroll=1
            if tick>23 and scroll==1:
                await panel.js("scrollTo(0,0)");scroll=2
            video,data,ps,badge,overlay,pic,pop=await asyncio.gather(page.evaluate(STATE),status(),panel.js(POPUP),
                sw.evaluate("async id=>({text:await chrome.action.getBadgeText({tabId:id}),color:await chrome.action.getBadgeBackgroundColor({tabId:id})})",tid),
                overlay_text(c),c.send('Page.captureScreenshot',{'format':'jpeg','quality':78,'captureBeyondViewport':False}),
                panel.send('Page.captureScreenshot',{'format':'jpeg','quality':84,'captureBeyondViewport':False}))
            if video['id']!=video_id:raise RuntimeError('Requested player changed identity during capture')
            # The closed shadow root also contains a style text node. Keep only the visible label.
            overlay = next((text for text in ('선택한 소리 성분 줄이는 중','Reducing selected components') if text in overlay),'')
            toolbar,hits=native_toolbar(hwnd,badge['color'])
            row={'at':round(tick,3),'video':{k:video[k] for k in ('time','paused','ready','muted','volume','error','message')},
                'panel':ps,'badge':badge,'overlayText':overlay,'nativeToolbar':toolbar is not None,'toolbarRgbHits':hits,
                'editing':data['editing'],'editedRuns':data['editedRuns'],'differenceRms':data['differenceRms'],
                'ready':data['ready'],'error':data.get('error'),'bypassed':data['bypassed']}
            if video['time']<previous-.4:
                result.setdefault('backwardJumps',[]).append({'at':round(tick,3),'from':previous,'to':video['time']})
            previous=video['time'];last_tick=tick;result['rows'].append(row)
            frame=make_frame(picture(pic),picture(pop),toolbar,row,kind)
            path=tmp/f'frame-{len(frames):04d}.jpg';frame.save(path,quality=86)
            frames.append((tick if frames else 0,path))
            quality=5*int(bool(overlay))+2*int(badge['text']=='−' and hits>4)+int(data['editing'])+int(tick>11 and tick<23)
            if quality>best:
                frame.save(capture/'feedback.png');best=quality
            ceiling=start+min(DURATION,tick+.45)
            await asyncio.sleep(max(0,ceiling-time.monotonic()))
        result['end']=await page.evaluate(STATE)
        result['localPlaybackSeconds']=await page.evaluate("()=>{qaFilmMix.n.stop();return qaFilmMix.c.currentTime-qaFilmMixStart}")
        result['realCaptureSeconds']=time.monotonic()-start
        result['lastFrameSeconds']=last_tick
        result['encoded']=await asyncio.to_thread(encode,tmp,frames,capture/'chrome-30s-muted.mp4')
        rows=result['rows'];end=result['end']
        result.update(observations=len(rows),overlayObservations=sum(bool(r['overlayText']) for r in rows),
            editedObservations=sum(r['editing'] for r in rows),badgeObservations=sum(r['badge']['text']=='−' for r in rows),
            toolbarObservations=sum(r['nativeToolbar'] for r in rows),
            amberPixelObservations=sum(r['nativeToolbar'] and r['badge']['text']=='−' and r['badge']['color'][:3]==[154,92,0] and r['toolbarRgbHits']>4 for r in rows),
            popupShowsReference=sum(bool(r['panel']['reference']) for r in rows),popupShowsClassCounter=any(r['panel']['classCounterPresent'] for r in rows),
            mediaProgressSeconds=end['time']-result['begin']['time'],feedbackText=sorted({r['overlayText'] for r in rows if r['overlayText']}),
            peakDifferenceRms=max(r['differenceRms'] for r in rows),distinctEditRuns=max(r['editedRuns'] for r in rows)-result['before']['editedRuns'])
        result.update(observed_visuals(rows), stillSha256=sha(capture/'feedback.png'))
        result['complete']=bool(result['mediaProgressSeconds']>=29 and result['overlayObservations'] and result['editedObservations']
            and not result.get('backwardJumps') and not end['error'] and not end['message'] and not end['paused'] and all(r['ready'] for r in rows))
        if not result['complete']: result['error']='The film did not satisfy media progression, continuous player identity/health, and visible feedback together.'
    except Exception as exc:
        result['error']=repr(exc)[:900]
        if 'page' in locals():
            try:result['failurePlayer']=await page.evaluate(STATE)
            except Exception:pass
    finally:
        await ctx.close()
        put_json(capture/'observation.json',result)
    return {k:v for k,v in result.items() if k not in ('rows','before')}

def observed_visuals(rows):
    amber=lambda r:r['badge']['text']=='−' and r['badge']['color'][:3]==[154,92,0] and r['nativeToolbar'] and r['toolbarRgbHits']>4
    return {'simultaneousOverlayAndNativeAmber':sum(bool(r['overlayText']) and amber(r) for r in rows),
        'popupEditingObservations':sum(r['panel']['state']=='선택한 소리 성분 줄이는 중' for r in rows),
        'observedPlayerVolumes':sorted({r['video']['volume'] for r in rows if r['video']['volume'] is not None})}

def write_report(out, summary):
    lines=['# Chrome 화면 녹화', '',
        '전용 Chrome 프로필에서 YouTube를 재생하면서, 같은 탭에 대사·음악·총성·파편·폭음이 섞인 라이선스 음원을 함께 재생했습니다. 편집기에서 총성 예시 하나를 등록해 음소거하고 기본 항목은 모두 원음으로 설정했습니다. 화면에는 실제 탭과 확장 프로그램 팝업을 나란히 배치했습니다. 녹화에는 음성 트랙이 없습니다. [비교 음원과 출처](../listen/SOURCES.md)', '',
        '시험 ZIP SHA-256 `'+summary['sha256']+'`.', '',
        '| 재생 시도 | 실제 영상 진행 | 화면 표시 관측 | 배지 관측 | 도구 모음 황색 픽셀 관측 | 판정 |',
        '|---|---:|---:|---:|---:|---|']
    for attempt in summary['attempts']:
        name=attempt['requestedSource']
        label='사용자 지정 영상' if name=='requested' else '대체 영상'
        count=attempt.get('observations',0)
        row=lambda key:str(attempt.get(key,0))+'/'+str(count) if count else '미측정'
        progress=f"{attempt['mediaProgressSeconds']:.2f}초" if 'mediaProgressSeconds' in attempt else '미측정'
        lines.append(f"| [{label}](<third-party-video-url-removed>'videoId']}) | {progress} | {row('overlayObservations')} | {row('badgeObservations')} | {row('amberPixelObservations')} | {'확인' if attempt['complete'] else '미충족'} |")
    for attempt in summary['attempts']:
        name=attempt['requestedSource']
        lines.extend(['','## '+('사용자 지정 영상' if name=='requested' else '대체 영상'),''])
        if attempt.get('encoded'):
            stream=attempt['encoded']
            lines.extend([f"[30초 무음 녹화]({name}/chrome-30s-muted.mp4) · [피드백 화면]({name}/feedback.png) · [시각별 측정값]({name}/observation.json)",'',
                f"디코딩한 {stream['nb_read_frames']}프레임, {stream['width']}×{stream['height']}, {stream['duration']}초. 영상 SHA-256 `{stream['sha256']}`.",
                '',f"실제 팝업의 등록음 항목을 {attempt['popupShowsReference']}회 읽었습니다. 이 빌드의 팝업에는 소리 종류별 감쇠 횟수 표시가 없습니다. 시험 중 엔진의 전체 편집 구간 시작 수는 {attempt['distinctEditRuns']}회였습니다."])
        if attempt.get('encoded'):
            volume='/'.join(f"{x:.0%}" for x in attempt['observedPlayerVolumes'])
            lines.extend(['',f"오버레이와 실제 황색 배지가 함께 보인 표본은 {attempt['simultaneousOverlayAndNativeAmber']}개였고, 팝업의 편집 상태는 {attempt['popupEditingObservations']}개 표본에서 표시됐습니다. 총 {attempt['observations']}번 캡처한 화면을 초당 20프레임으로 인코딩했습니다. 동일 장면은 다음 관측까지 유지됩니다.",
                '',f"Chrome {attempt['browser']}. 플레이어 음량을 처음에 22%로 설정했고 녹화 표본에서 관측된 음량은 {volume}였습니다. 라이선스 음원은 {attempt['localPlaybackSeconds']:.3f}초 재생됐습니다."])
        if attempt.get('error'):
            lines.extend(['', '시험 기록의 종료 사유는 `'+attempt['error'].replace('|','/')+'`입니다.'])
        if not attempt.get('encoded'):
            lines.append(f"[시도 기록]({name}/observation.json)")
    (out/'film.md').write_text('\n'.join(lines)+'\n',encoding='utf8')

async def main(a):
    assert sha(a.archive)==a.sha256.lower()
    inputs=json.loads((LISTEN/'inputs.json').read_bytes())
    assert sha(MEDIA/'mix.wav')==next(c['inputSha256'] for c in inputs['cases'] if c['name']=='mix')
    assert sha(MEDIA/'gunshot-reference.wav')==inputs['references']['gunshot']['sha256']
    a.output.mkdir(parents=True,exist_ok=False)
    summary={'zip':a.archive.name,'sha256':a.sha256,'inputs':{'mix':sha(MEDIA/'mix.wav'),'reference':sha(MEDIA/'gunshot-reference.wav'),
        'credits':'../listen/SOURCES.md','sources':[{'source':r['source'],'author':r['author'],'license':r['license']} for r in inputs['sources'].values()]},
        'method':'Screenshots from the specified video tab and genuine action popup target; toolbar crop from the matching temporary-profile Chrome window only. Silent H.264, no audio recorder or YouTube waveform. Composite labels are QA annotations. Extension code is loaded unchanged. One registered effect muted, ordinary controls all unity. YouTube volume initially set to 22%; the site may restore its own volume during playback. This is visual feedback evidence, not a source attribution or quality score.','attempts':[]}
    async with async_playwright() as pw:
        for kind,ident in [('requested',VIDEO_ID),('fallback',FALLBACK)]:
            with tempfile.TemporaryDirectory(prefix='hush-vis-'+kind+'-',ignore_cleanup_errors=True) as temp:
                tmp=Path(temp)
                with ZipFile(a.archive) as z:
                    z.extractall(tmp/'extension')
                    assert all((tmp/'extension'/k).read_bytes()==z.read(k) for k in z.namelist())
                obs=await record(a,pw,tmp,a.output,ident,kind);summary['attempts'].append(obs)
                put_json(a.output/'summary.json',summary)
                print(kind,obs.get('complete'),obs.get('error'),obs.get('mediaProgressSeconds'),obs.get('overlayObservations'),flush=True)
                if obs['complete']:
                    summary['selected']=kind;break
    put_json(a.output/'summary.json',summary)
    write_report(a.output,summary)
    return 0 if 'selected' in summary else 2

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,required=True);parser.add_argument('--sha256',required=True)
    parser.add_argument('--output',type=Path,default=ROOT/'eval/components-rt/film')
    parser.add_argument('--browser',default='C:/Program Files/Google/Chrome/Application/chrome.exe')
    raise SystemExit(asyncio.run(main(parser.parse_args())))
