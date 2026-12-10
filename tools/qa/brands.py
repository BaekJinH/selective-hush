"""Smoke-test an unpacked build in an installed Chromium browser using a disposable profile."""
import argparse, hashlib, json, tempfile, time
from pathlib import Path
from playwright.sync_api import sync_playwright

def run(executable, name):
    ext=Path('dist/extension').resolve()
    zip_sha=hashlib.sha256(Path('dist/selective-hush.zip').read_bytes()).hexdigest()
    report={'browserName':name,'bundle':str(ext.name),'zipSha256':zip_sha}
    with sync_playwright() as pw, tempfile.TemporaryDirectory(prefix='hush-brand-',ignore_cleanup_errors=True) as profile:
        flags=[] if name=='chrome' else [f'--load-extension={ext}',f'--disable-extensions-except={ext}']
        ctx=pw.chromium.launch_persistent_context(profile,executable_path=executable,headless=True,
            ignore_default_args=['--disable-extensions','--mute-audio'],args=[
            '--enable-unsafe-extension-debugging','--autoplay-policy=no-user-gesture-required',
            '--disable-background-networking','--disable-component-update',*flags])
        try:
            cdp=ctx.browser.new_browser_cdp_session()
            report['version']=ctx.browser.version
            try:
                sw=ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event('serviceworker',timeout=2500)
                extension_id=sw.url.split('/')[2]
            except Exception:
                manager=ctx.pages[0]
                manager.goto('chrome://extensions/')
                if not manager.locator('extensions-manager').evaluate('m=>m.inDevMode'):
                    manager.locator('extensions-toolbar').locator('#devMode').click()
                manager.wait_for_function("document.querySelector('extensions-manager')?.inDevMode")
                extension_id=cdp.send('Extensions.loadUnpacked',{'path':str(ext)})['id']
                manager.wait_for_timeout(1500)
                report['installation']=manager.evaluate("""async id=>{
                  const info=await chrome.developerPrivate.getExtensionInfo(id);
                  return {state:info.state,errors:info.runtimeErrors.map(e=>e.message),warnings:info.installWarnings};
                }""",extension_id)
            sw=ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event('serviceworker',timeout=10000)
            sw.evaluate("() => chrome.storage.local.set({settings:{guard:true}})")
            report['guardOn']=sw.evaluate("async()=> (await chrome.storage.local.get('settings')).settings.guard === true")
            report['extensionVersion']=sw.evaluate("()=>chrome.runtime.getManifest().version")
            page=ctx.pages[0]
            url='http://127.0.0.1/hush-brand-test'
            page.route(url,lambda route:route.fulfill(content_type='text/html',body='<title>Hush capture test</title><button>Play test signal</button>'))
            page.goto(url)
            page.evaluate("""() => {document.querySelector('button').onclick=async()=>{
                const c=new AudioContext();await c.resume();const o=c.createOscillator(),g=c.createGain();o.connect(g).connect(c.destination);
                g.gain.value=0;for(let i=1;i<7;i++){g.gain.setValueAtTime(.025,c.currentTime+i);g.gain.setValueAtTime(0,c.currentTime+i+.18);}o.start();};}""")
            targets=cdp.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]})['targetInfos']
            outer=next((t for t in targets if t['url']==url),targets[0])
            cdp.send('Extensions.triggerAction',{'id':extension_id,'targetId':outer['targetId']})
            sw=ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event('serviceworker',timeout=10000)
            report['workerLoaded']=True
            page.get_by_role('button').click()
            time.sleep(3.5)
            tabs=sw.evaluate('()=>chrome.tabCapture.getCapturedTabs()')
            report['captured']=tabs
            if tabs:
                report['status']=sw.evaluate("id=>chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})",tabs[0]['tabId'])
        except Exception as e: report['error']=str(e)
        finally:ctx.close()
    dest=Path('eval/evidence/v4')/(name+'-smoke.json');dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(report,indent=2),encoding='utf8');print(report)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('executable');parser.add_argument('name',choices=['chrome','edge'])
    args=parser.parse_args();run(args.executable,args.name)

