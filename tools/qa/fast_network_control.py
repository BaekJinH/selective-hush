"""Calibrate the health run's NetLog attribution using one separate localhost-only test extension."""
import argparse
import asyncio
import json
import tempfile
from hashlib import sha256
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from playwright.async_api import async_playwright
from fast_health import OUT, Monitor


class Endpoint(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.observed.append(self.path)
        self.send_response(200)
        self.send_header('Content-Type','text/plain')
        self.end_headers()
        self.wfile.write(b'test-only')

    def log_message(self,*args):
        pass


async def calibrate(browser, temp, url):
    ext=temp/'network-control'
    ext.mkdir()
    manifest={'manifest_version':3,'name':'Selective Hush local network observer control','version':'1.0',
              'host_permissions':['http://127.0.0.1/*'],'background':{'service_worker':'wake.js'}}
    (ext/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
    (ext/'wake.js').write_text('chrome.runtime.onInstalled.addListener(()=>{});',encoding='utf-8')
    logfile=temp/'control-netlog.json'
    requests, errors=[],[]
    async with async_playwright() as pw:
        context=await pw.chromium.launch_persistent_context(str(temp/'profile'),executable_path=browser,headless=True,
            ignore_default_args=['--disable-extensions'],args=['--enable-unsafe-extension-debugging',
               '--disable-background-networking','--disable-component-update','--log-net-log='+str(logfile)])
        try:
            version=context.browser.version
            root=await context.browser.new_browser_cdp_session()
            extension_id=(await root.send('Extensions.loadUnpacked',{'path':str(ext)}))['id']
            sw=context.service_workers[0] if context.service_workers else await context.wait_for_event('serviceworker')
            targets=(await root.send('Target.getTargets'))['targetInfos']
            target=next(t for t in targets if t['url']==sw.url)
            monitor=Monitor(root,requests,errors)
            await monitor.attach(target['targetId'])
            await monitor.send('Network.enable',{})
            reply=await sw.evaluate("async url=>(await fetch(url)).text().then(t=>t.length)",url)
        finally:
            await context.close()
    data=json.loads(logfile.read_bytes())
    event_type=data['constants']['logEventTypes']['URL_REQUEST_START_JOB']
    rows=[e['params'] for e in data['events'] if e['type']==event_type and e.get('params',{}).get('url')==url]
    attributed=[p for p in rows if extension_id in json.dumps(p)]
    return {'method':'Separate temporary MV3 test extension and profile; exactly one HTTP fetch to a 127.0.0.1 listener. The frozen product was not loaded in this profile.',
            'chromeVersion':version,'controlExtensionId':extension_id,'responseBytes':reply,
            'cdpObserved':requests.count(url),'netLogURLRequestJobs':len(rows),'netLogAttributedByExtensionId':len(attributed),
            'netLogFields':[{k:v for k,v in p.items() if k in ('url','initiator','network_isolation_key','site_for_cookies')} for p in rows]}


async def main(args):
    path=OUT/'health.json'
    report=json.loads(path.read_text(encoding='utf-8'))
    if sha256(Path(args.archive).read_bytes()).hexdigest()!=report['archiveSha256']:
        raise ValueError('Production trace does not refer to this archive')
    server=ThreadingHTTPServer(('127.0.0.1',0),Endpoint)
    server.observed=[]
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix='hush-net-control-',ignore_cleanup_errors=True) as temp:
            result=await calibrate(args.browser,Path(temp),'http://127.0.0.1:'+str(server.server_port)+'/network-attribution-control')
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    result['loopbackRequestsReceived']=len(server.observed)
    valid=(result['cdpObserved']==1 and result['netLogAttributedByExtensionId']==1
           and result['loopbackRequestsReceived']==1 and result['responseBytes']==9
           and result['chromeVersion']==report['chromeVersion'])
    audit=report['A10']
    if 'beforeAttributionControl' not in audit:
        audit['beforeAttributionControl']=audit['status']
    audit['attributionPositiveControl']=result
    if audit['cdpExternal'] or audit['netlogExternal']:
        audit['status']='FAIL'
    elif valid and audit['cdpBundledCount']>0 and audit['netlogAllJobs']>0 and report['A9']['recovered'] and not report.get('error'):
        audit['status']='PASS'
    else:
        audit['status']='UNVERIFIED'
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(ascii(result),audit['status'])
    return int(audit['status']!='PASS')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',required=True)
    parser.add_argument('--archive',required=True)
    raise SystemExit(asyncio.run(main(parser.parse_args())))
