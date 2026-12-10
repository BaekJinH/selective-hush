"""Measure the installed component extension during ordinary non-YouTube site playback."""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile
from urllib.parse import urlparse
import re

from playwright.async_api import async_playwright

from fast_chrome import TERMINAL
from selective_playback import add_meter
from sites import Attached, SELECT_VIDEO, SITES, VIDEO


def stamp():
    return datetime.now(timezone.utc).isoformat()


TWITCH_DIRECTORY = '<third-party-video-url-removed>'

# The live directory contains sidebar and category links too. Choose a visible
# stream title linking directly to a public channel inside the main listing.
TWITCH_CARDS = r"""() => {
  const main = document.querySelector('main, [role="main"]');
  if (!main) return [];
  const visible = el => {
    const b=el.getBoundingClientRect(), s=getComputedStyle(el);
    return b.width>0 && b.height>0 && b.bottom>0 && b.right>0 &&
      b.top<innerHeight && b.left<innerWidth && s.visibility!=='hidden' && s.display!=='none';
  };
  const cards = new Map();
  for (const a of main.querySelectorAll('a[data-a-target="preview-card-channel-link"], a[data-a-target="preview-card-title-link"], a[href]')) {
    if (!visible(a)) continue;
    const url = new URL(a.href);
    if (url.origin!==location.origin || !/^\/[a-z0-9_]{2,25}\/?$/i.test(url.pathname)) continue;
    const key = url.pathname.toLowerCase().replace(/\/$/,'');
    if (['/directory','/following','/videos','/search','/login','/signup','/settings','/downloads'].includes(key)) continue;
    const channelAnchor=a.matches('[data-a-target="preview-card-channel-link"]');
    let title=a.closest('h2,h3') || a.querySelector('h2,h3,[data-a-target="preview-card-title"]') ||
      (a.matches('[data-a-target="preview-card-title-link"]') ? a : null);
    // Current Twitch can place the stream title and channel link in adjacent
    // elements inside one card. Stop before an ancestor joins two channels.
    for (let box=a.parentElement, depth=0; channelAnchor && !title && box && depth<9; ++depth,box=box.parentElement) {
      const siblings=[...box.querySelectorAll('a[data-a-target="preview-card-channel-link"]')];
      if (siblings.some(link=>new URL(link.href).pathname.toLowerCase().replace(/\/$/,'')!==key)) break;
      title=[...box.querySelectorAll('[data-a-target*="card-title"],[data-test-selector*="card-title"],[data-test-selector*="stream-title"],[title],h2,h3,h4')]
        .find(el=>visible(el) && el.innerText.trim() && el.innerText.trim()!==a.innerText.trim() &&
          !el.closest('[data-a-target="preview-card-channel-link"],[data-a-target="preview-card-game-link"]') &&
          (!el.getAttribute('title') || el.getAttribute('title').trim()===el.innerText.trim()));
    }
    // Image-only title links can sit beside a visibly named channel link.
    // Record the displayed channel name explicitly when that is the only title.
    if (!title && channelAnchor && a.innerText.trim()) title=a;
    if (!title || !visible(title) || !title.innerText.trim()) continue;
    const renderedLinkText=a.innerText.trim(), lines=renderedLinkText.split(/\n+/).map(t=>t.trim()).filter(Boolean);
    const joined=title===a && channelAnchor && lines.length>1;
    const item={url:url.href,title:joined?lines.slice(0,-1).join(' '):title.innerText.trim(),
      titleKind:joined || title!==a || !channelAnchor ? 'displayed stream title' : 'displayed channel name',
      channelLabel:channelAnchor?lines[lines.length-1]:null,renderedLinkText,titleTarget:title.getAttribute('data-a-target')||title.tagName};
    if (!cards.has(key) || (cards.get(key).titleKind==='displayed channel name' && item.titleKind==='displayed stream title')) cards.set(key,item);
  }
  return [...cards.values()].slice(0,8);
}"""

# A network/player timeout alone is not proof that the channel went offline.
# Only explicit channel/player UI can authorize trying the next rendered card.
TWITCH_PLAYER = r"""() => {
  const shown = el => el && el.getClientRects().length && getComputedStyle(el).visibility!=='hidden';
  const main = document.querySelector('main,[role="main"]') || document.body;
  const panel = [...main.querySelectorAll('#offline-channel-main-content, [data-a-target="offline-channel-main-content"], [data-a-target="player-overlay-offline-channel"]')].find(shown);
  const areas = [...main.querySelectorAll('[data-a-target="video-player"], .video-player, [data-a-target="channel-header-layout"], [data-test-selector="channel-info-content"]')].filter(shown);
  const lines=areas.flatMap(el=>el.innerText.split(/\n/)).map(t=>t.trim()).filter(Boolean);
  const explicit=lines.find(t=>/^(offline|오프라인)$|(?:channel|stream|broadcaster) is (?:currently )?offline|(?:현재|채널이|채널은) 오프라인/i.test(t));
  const error=lines.find(t=>/error|network error|오류|에러|문제가 발생|unsupported|not available|이용할 수 없/i.test(t));
  const videos=[...main.querySelectorAll('video')].map(v=>({ready:v.readyState,paused:v.paused,time:v.currentTime,
    muted:v.muted,ended:v.ended,error:v.error?.message||null}));
  return {offline:!!(panel||explicit),offlineEvidence:panel?.innerText.trim().slice(0,180)||explicit||null,
    offlineElement:panel?.id||panel?.getAttribute('data-a-target')||null,playerError:error?.slice(0,200)||null,videos};
}"""


async def select_twitch_from_directory(page,report):
    selection={'url':page.url,'title':await page.title(),'cards':[],'attempts':[]}
    report['directorySelection']=selection
    async def get_cards():
        for poll in range(48):
            cards=await page.evaluate(TWITCH_CARDS)
            if cards:return cards
            if poll in (5,18):
                candidates=page.locator('main a[data-a-target="preview-card-channel-link"],[role="main"] a[data-a-target="preview-card-channel-link"]')
                if await candidates.count():
                    await candidates.first.scroll_into_view_if_needed(timeout=4000)
            await asyncio.sleep(.4)
        return []
    selection['cards']=await get_cards()
    selection['listedUtc']=stamp()
    # Preserve rendered public card metadata to explain a changed layout.
    selection['displayedLinks']=await page.evaluate("""()=>{const main=document.querySelector('main,[role="main"]');
      return [...(main?.querySelectorAll('a[data-a-target="preview-card-channel-link"]')||[])].slice(0,6).map(a=>{
        const r=a.getBoundingClientRect(),el=a.closest('article')||a.parentElement?.parentElement?.parentElement;
        return {url:a.href,label:a.innerText,title:a.title,target:a.dataset.aTarget,
          bounds:[r.x,r.y,r.width,r.height].map(Math.round),cardText:el?.innerText.trim().slice(0,240)};
      });}""")
    if not selection['cards']:
        selection['directoryReadiness']=await page.evaluate("""()=>{const main=document.querySelector('main,[role="main"]');
          return {ready:document.readyState,mainPresent:!!main,
            headings:[...(main?.querySelectorAll('h1,h2,h3')||[])].filter(e=>e.getClientRects().length).slice(0,5).map(e=>e.innerText.slice(0,120)),
            listedPreviewTargets:[...(main?.querySelectorAll('a[data-a-target*="preview"]')||[])].slice(0,5).map(e=>e.dataset.aTarget)};
        }""")
        raise RuntimeError('No visible stream title linking to a channel in the Twitch live directory')
    for card in selection['cards'][:3]:
        row={'listedUrl':card['url'],'listedTitle':card['title'],'listedChannel':card['channelLabel'],'renderedLinkText':card['renderedLinkText'],'startedUtc':stamp()}
        selection['attempts'].append(row)
        response=await page.goto(card['url'],wait_until='domcontentloaded',timeout=30000)
        row.update(httpStatus=response.status if response else None,finalUrl=page.url)
        if urlparse(page.url).path.rstrip('/').lower()!=urlparse(card['url']).path.rstrip('/').lower() or urlparse(page.url).netloc!='www.twitch.tv':
            raise RuntimeError('Listed Twitch channel redirected to a different page')
        ready=False
        offline_reads=0
        for _ in range(46):
            state=await page.evaluate(TWITCH_PLAYER)
            offline_reads=offline_reads+1 if state['offline'] else 0
            if offline_reads>=3:break
            ready=not state['offline'] and any(v['ready']>=2 and not v['ended'] and not v['error'] for v in state['videos'])
            if ready:break
            await asyncio.sleep(.4)
        row.update(pageTitle=await page.title(),readiness=state,consecutiveOfflineObservations=offline_reads,finishedUtc=stamp())
        if offline_reads>=3:
            row['outcome']='explicitly offline'
            continue
        if not ready:
            row['outcome']='no ready player; offline not established'
            raise RuntimeError('Listed public Twitch channel did not reach media readyState 2')
        row['outcome']='ready'
        report.update(publicMediaLink=card['url'],publicPlayerStatus=row['httpStatus'])
        return
    raise RuntimeError('All attempted rendered Twitch channels explicitly reported offline')


async def observe(browser,archive,site,report):
    with tempfile.TemporaryDirectory(prefix='hush-site-component-',ignore_cleanup_errors=True) as tmp:
        ext=Path(tmp)/'ext'
        with ZipFile(archive) as z:
            z.extractall(ext)
            assert all(z.read(name)==(ext/name).read_bytes() for name in z.namelist())
        async with async_playwright() as pw:
            ctx=await pw.chromium.launch_persistent_context(str(Path(tmp)/'profile'),executable_path=browser,
                headless=False,ignore_default_args=['--disable-extensions','--mute-audio'],args=[
                    '--window-position=-10000,-10000','--window-size=1000,700','--enable-unsafe-extension-debugging',
                    '--disable-background-networking','--autoplay-policy=no-user-gesture-required'])
            try:
                root=await ctx.browser.new_browser_cdp_session()
                eid=(await root.send('Extensions.loadUnpacked',{'path':str(ext)}))['id']
                matches=lambda sw:sw.url.startswith('chrome-extension://'+eid+'/')
                sw=next((worker for worker in ctx.service_workers if matches(worker)),None)
                if not sw:sw=await ctx.wait_for_event('serviceworker',predicate=matches,timeout=10000)
                page=ctx.pages[0];report['browser']=ctx.browser.version
                response=await page.goto(report['requestedUrl'],wait_until='domcontentloaded',timeout=40000)
                report['httpStatus']=response.status if response else None
                if site=='twitch-directory':
                    await select_twitch_from_directory(page,report)
                if site=='chzzk':
                    link=page.locator('a[href*="/live/"]').first
                    await link.wait_for(state='attached',timeout=10000)
                    response=await page.goto(await link.evaluate('a=>a.href'),wait_until='domcontentloaded',timeout=30000)
                    report['publicPlayerStatus']=response.status if response else None
                if site=='twitch-other':
                    # Use a public media link actually shown by Twitch if the
                    # project's prior channel is currently offline or silent.
                    link=page.locator('a[href^="/videos/"],a[data-a-target="side-nav-card"]').first
                    await link.wait_for(state='attached',timeout=15000)
                    player_url=await link.evaluate('a=>a.href')
                    report['publicMediaLink']=player_url
                    response=await page.goto(player_url,wait_until='domcontentloaded',timeout=30000)
                    report['publicPlayerStatus']=response.status if response else None
                await page.locator('video').first.wait_for(state='attached',timeout=18000)
                if site.startswith('twitch'):
                    await page.wait_for_function("Array.from(document.querySelectorAll('video')).some(v=>v.readyState>=2)",timeout=18000)
                video=await page.evaluate_handle(SELECT_VIDEO)
                await asyncio.wait_for(video.evaluate("""async v=>{
                  v.muted=false;v.volume=.5;
                  if(v.ended)v.currentTime=0;
                  await Promise.race([v.play(),new Promise(resolve=>setTimeout(resolve,4000))]);
                }"""),8)
                await asyncio.sleep(1)
                report.update(finalUrl=page.url,title=await page.title(),initial=await video.evaluate(VIDEO))
                targets=(await root.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
                selected=next(t['targetId'] for t in targets if t['url']==page.url)
                await root.send('Extensions.triggerAction',{'id':eid,'targetId':selected})
                for _ in range(60):
                    active=await sw.evaluate("async()=>(await chrome.tabCapture.getCapturedTabs()).filter(t=>t.status==='active')")
                    if len(active)==1:break
                    await asyncio.sleep(.15)
                if len(active)!=1:raise RuntimeError(f'Expected one active capture: {active}')
                tid=active[0]['tabId']
                all_targets=(await root.send('Target.getTargets'))['targetInfos']
                client=Attached(root)
                await client.attach(next(t['targetId'] for t in all_targets if t['url']==sw.url.rsplit('/',1)[0]+'/offscreen.html'))
                await add_meter(client,'dry','MediaStreamAudioSourceNode')
                await add_meter(client,'wet','GainNode',TERMINAL)
                await client.js("""(async()=>{
                  const ctx=meters.wet.node.context;await ctx.setSinkId({type:'none'});
                  for(const key of ['dry','wet']){
                    const row=meters[key];row.analyser=ctx.createAnalyser();
                    row.analyser.fftSize=4096;row.node.connect(row.analyser);
                  }return true;
                })()""")
                report['before']=await video.evaluate(VIDEO)
                rows=[]
                for _ in range(15):
                    await asyncio.sleep(.5)
                    energy=await client.js("""(()=>{
                      const value={};
                      for(const key of ['dry','wet']){
                        const a=meters[key].analyser,x=new Float32Array(a.fftSize);
                        a.getFloatTimeDomainData(x);value[key]=Math.sqrt(x.reduce((s,v)=>s+v*v,0)/x.length);
                      }return value;
                    })()""")
                    state=(await sw.evaluate("id=>chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})",tid))['value']
                    rows.append({**energy,'active':state['active'],'ready':state['ready'],'error':state.get('error')})
                after=await video.evaluate(VIDEO)
                report.update(after=after,observations=rows,levels=state['levels'])
                report['mediaAdvanceSeconds']=after['time']-report['before']['time']
                report['passed']=report['mediaAdvanceSeconds']>=2 and not after['muted'] and not after['paused'] and all(
                    row['active'] and row['ready'] and not row['error'] for row in rows) and max(
                    min(row['dry'],row['wet']) for row in rows)>.0002
            finally:await ctx.close()


async def main(args):
    digest=hashlib.sha256(args.archive.read_bytes()).hexdigest()
    if digest!=args.sha256:raise ValueError('Wrong versioned ZIP')
    report={'sha256':digest,'archive':args.archive.name,'sites':[],
            'method':'New installed headed Chrome profiles, normal public media players and packaged tabCapture. '
                     'Same-graph dry and terminal RMS, active processor and advancing media time. '
                     'Silent output sink during monitoring. No fixture injection or redistribution of site audio.'}
    sites=['naver','news','twitch','twitch-other','chzzk']
    if args.twitch_url:sites=['twitch-retry']
    if args.twitch_directory:sites=['twitch-directory']
    for site in sites:
        if site=='chzzk' and any(r['site']=='naver' and r.get('passed') for r in report['sites']):continue
        if site=='twitch-other' and any(r['site']=='twitch' and r.get('passed') for r in report['sites']):continue
        url=TWITCH_DIRECTORY if site=='twitch-directory' else args.twitch_url or SITES['twitch' if site=='twitch-other' else site]
        row={'site':site,'requestedUrl':url,'startedUtc':stamp(),'passed':False}
        report['sites'].append(row)
        try:await asyncio.wait_for(observe(args.browser,args.archive,site,row),175 if site=='twitch-directory' else 115)
        except Exception as error:row['error']=f'{type(error).__name__}: {error}'
        row['finishedUtc']=stamp()
        args.output.parent.mkdir(exist_ok=True,parents=True)
        args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
        print(site,row.get('httpStatus'),row['passed'],row.get('mediaAdvanceSeconds'),ascii(row.get('error')),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',required=True);parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--sha256',required=True);parser.add_argument('--output',type=Path,required=True)
    twitch=parser.add_mutually_exclusive_group()
    twitch.add_argument('--twitch-url',help='A currently listed public Twitch channel to retry.')
    twitch.add_argument('--twitch-directory',action='store_true',help='Choose a visible stream title from the public Twitch live directory.')
    args=parser.parse_args()
    if args.twitch_url:
        url=urlparse(args.twitch_url)
        if url.scheme!='https' or url.hostname!='www.twitch.tv' or not re.fullmatch(r'/[\w]+/?',url.path):
            parser.error('Retry needs a public Twitch channel URL')
    asyncio.run(main(args))
