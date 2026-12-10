// node tools/qa/local.mjs <unpacked-dir> <Chromium exe> [licensed fixture WAV]
// Optional 30-second target-only video capture: set HUSH_QA_RECORD=1.
import {spawn, execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile, writeFile, mkdir, mkdtemp, stat} from 'node:fs/promises';
import {createServer} from 'node:http';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {setTimeout as wait} from 'node:timers/promises';
import {latencyTrial} from './latency.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '../..');
const [extension, executable, fixture] = process.argv.slice(2).map(p => path.resolve(p));
if (!extension || !executable) throw Error('Usage: node tools/qa/local.mjs <unpacked-dir> <Chromium exe> [fixture WAV]');
await stat(path.join(extension, 'manifest.json'));
const manifest = JSON.parse(await readFile(path.join(extension,'manifest.json'),'utf8'));
const evidenceVersions = {'0.5.0.1':'v5-preview','0.5.0.2':'v5-preview-c','0.4.0':'v4'};
const evidence = path.join(root, 'eval/evidence', evidenceVersions[manifest.version] ?? 'v4');
await mkdir(evidence, {recursive:true});
await mkdir(path.join(root,'work'), {recursive:true});
const scratch = await mkdtemp(path.join(root, 'work/qa-'));
const results = {method:'Isolated Chromium, shipped unpacked extension, genuine tab capture. QA observes a parallel post-gain tap using DevTools.', attempts:[], fixture:fixture && path.basename(fixture)};
const netPath = path.join(scratch, 'netlog.json');
const latencyMode=process.env.HUSH_QA_LATENCY;
const finalProbe=process.env.HUSH_QA_FINAL==='1';
const trackStops=[];
const server = createServer(async (req,res) => {
  try {
    if (req.url === '/fixture.wav' && fixture) {
      res.writeHead(200,{'content-type':'audio/wav','x-fixture-name':path.basename(fixture)});
      res.end(await readFile(fixture));
    } else if (req.url === '/') {
      res.writeHead(200,{'content-type':'text/html; charset=utf-8'});
      res.end(await readFile(path.join(here,'player.html')));
    } else {res.writeHead(404);res.end();}
  } catch {res.writeHead(500);res.end();}
});
await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
const site = 'http://127.0.0.1:' + server.address().port + '/';
const urlClass = u => u.startsWith('chrome-extension:') ? 'bundled' : /^(https?|wss?):/.test(u) ? 'network' : 'internal';
const network = [];
const cdpErrors = [];

class DevTools {
  constructor(socket) {
    this.socket = socket; this.pending = new Map(); this.id = 0;
    socket.addEventListener('message', event => {
      const m = JSON.parse(event.data);
      if (m.id) {
        const done = this.pending.get(m.id);
        if (done) {
          this.pending.delete(m.id);
          m.error ? done.reject(Error(m.error.message)) : done.resolve(m.result);
        }
      } else if(m.method==='Runtime.bindingCalled' && m.params.name==='hushTrackStopped') {
        trackStops.push(JSON.parse(m.params.payload));
      } else if (m.method === 'Target.attachedToTarget') {
        const child=m.params.sessionId;
        (async()=>{
          if(m.params.targetInfo.type==='worker') {
            await this.cmd('Network.enable',{},child);
            await this.cmd('Runtime.enable',{},child);
          }
        })().catch(e=>cdpErrors.push(String(e))).finally(()=>this.cmd('Runtime.runIfWaitingForDebugger',{},child).catch(()=>{}));
      } else if (m.method === 'Network.requestWillBeSent') {
        const r = m.params;
        network.push({url:r.request.url, document:r.documentURL, initiator:r.initiator?.stack?.callFrames?.[0]?.url,session:m.sessionId});
      } else if (['Runtime.exceptionThrown','Log.entryAdded'].includes(m.method)) {
        const text = m.params.exceptionDetails?.exception?.description ?? m.params.entry?.text;
        if (text) cdpErrors.push(text);
      }
    });
  }
  cmd(method, params = {}, sessionId) {
    const id = ++this.id;
    const promise = new Promise((resolve,reject) => this.pending.set(id,{resolve,reject}));
    this.socket.send(JSON.stringify({id,method,params,sessionId}));
    const timer = setTimeout(() => this.pending.get(id)?.reject(Error('CDP timeout: '+method)),15000);
    return promise.finally(() => clearTimeout(timer));
  }
  async evaluate(session, expression) {
    const answer = await this.cmd('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true},session);
    if (answer.exceptionDetails) throw Error(answer.exceptionDetails.exception?.description ?? answer.exceptionDetails.text);
    return answer.result.value;
  }
  async attach(info) {
    const {sessionId} = await this.cmd('Target.attachToTarget',{targetId:info.targetId,flatten:true});
    await this.cmd('Network.enable',{},sessionId).catch(()=>{});
    await this.cmd('Log.enable',{},sessionId).catch(()=>{});
    await this.cmd('Runtime.enable',{},sessionId);
    return sessionId;
  }
  async target(matches) {
    return until(async () => (await this.cmd('Target.getTargets')).targetInfos.find(matches), 'target discovery');
  }
}
async function until(check, desc, ms = 15000) {
  const start = Date.now();
  while (Date.now()-start<ms) {const val=await check(); if(val) return val; await wait(100);}
  throw Error('Timeout: '+desc);
}
function median(v) {return [...v].sort((a,b)=>a-b)[Math.floor(v.length/2)];}
let browser, cdp;
async function start(id, attempt) {
  const profile=path.join(scratch,'profile-'+attempt);
  await mkdir(profile);
  const displayFlags=latencyMode?['--window-position=-10000,-10000']:['--headless=new','--disable-gpu','--no-sandbox'];
  const flags=[...displayFlags,'--no-first-run','--no-default-browser-check',
    '--disable-background-networking','--disable-component-update','--disable-sync','--disable-default-apps',
    ...(!latencyMode?['--disable-background-timer-throttling','--disable-renderer-backgrounding']:[]),'--autoplay-policy=no-user-gesture-required',
    '--enable-unsafe-extension-debugging','--remote-debugging-port=0','--window-size=960,600',
    '--user-data-dir='+profile,'--load-extension='+extension,'--disable-extensions-except='+extension,
    '--allowlisted-extension-id='+id,'--log-net-log='+netPath,site];
  browser = spawn(executable, flags,{windowsHide:true,stdio:['ignore','ignore','pipe']});
  browser.stderr.on('data',() => {});
  const connection = await until(async()=>{
    if (browser.exitCode!==null) throw Error('Chromium exited '+browser.exitCode);
    try {return (await readFile(path.join(profile,'DevToolsActivePort'),'utf8')).trim().split(/\r?\n/);} catch {return null;}
  },'Chromium DevToolsActivePort');
  const socket = new WebSocket('ws://127.0.0.1:'+connection[0]+connection[1]);
  await new Promise((resolve,reject)=>{socket.addEventListener('open',resolve,{once:true});socket.addEventListener('error',reject,{once:true});});
  cdp = new DevTools(socket);
  results.version = await cdp.cmd('Browser.getVersion');
  const swInfo=await cdp.target(t=>t.type==='service_worker' && t.url.endsWith('/sw.js'));
  return {swInfo,id:new URL(swInfo.url).hostname, port:connection[0]};
}
async function stopBrowser() {
  if (!browser) return;
  const closed = browser.exitCode===null ? new Promise(resolve=>browser.once('exit',resolve)) : Promise.resolve();
  await cdp?.cmd('Browser.close').catch(()=>{});
  await Promise.race([closed,wait(3000)]);
  if (browser.exitCode===null) browser.kill();
  cdp?.socket.close();
}
async function screenshot(session,file) {
  const snap=await cdp.cmd('Page.captureScreenshot',{format:'png'},session);
  await writeFile(path.join(evidence,file),Buffer.from(snap.data,'base64'));
}
const predicted=createHash('sha256').update(extension,process.platform==='win32'?'utf16le':'utf8').digest('hex').slice(0,32).replace(/[0-9a-f]/g,c=>String.fromCharCode(97+parseInt(c,16)));
let extensionId;
try {
  let session=await start(predicted,1);
  if(session.id!==predicted) {const id=session.id; await stopBrowser(); session=await start(id,2);}
  extensionId = session.id;
  const sw=await cdp.attach(session.swInfo);
  const playerInfo=await cdp.target(t=>t.type==='page' && t.url===site);
  const player=await cdp.attach(playerInfo);
  if(latencyMode) {
    await cdp.cmd('Page.enable',{},player);
    await cdp.cmd('Page.navigate',{url:site},player);
    // Some new headful profiles defer their initial tab. Materialize the same
    // checked-in local player while keeping its loopback-only document origin.
    if(!await cdp.evaluate(player,"Boolean(document.querySelector('#start'))")) {
      const {frameTree}=await cdp.cmd('Page.getFrameTree',{},player);
      await cdp.cmd('Page.setDocumentContent',{frameId:frameTree.frame.id,html:await readFile(path.join(here,'player.html'),'utf8')},player);
    }
  }
  await until(()=>cdp.evaluate(player,"Boolean(document.querySelector('#start'))"),'local test player loaded');
  await cdp.evaluate(player,"document.querySelector('#start').click()");
  await until(()=>cdp.evaluate(player,"typeof ctx!=='undefined' && ctx?.state==='running'"),'source audio clock');
  await wait(700);
  const baseline=await cdp.evaluate(player,'clockStamp()');
  const sourceClocks=[baseline];
  // The QA creates the normal USER_MEDIA document early to install passive probes.
  await cdp.evaluate(sw,`chrome.offscreen.createDocument({url:'offscreen.html',reasons:['USER_MEDIA'],justification:'Local isolated verification of captured audio.'})`);
  const offInfo=await cdp.target(t=>t.url.endsWith('/offscreen.html'));
  const off=await cdp.attach(offInfo);
  await cdp.cmd('Runtime.addBinding',{name:'hushTrackStopped'},off);
  await cdp.cmd('Target.setAutoAttach',{autoAttach:true,waitForDebuggerOnStart:true,flatten:true},off);
  if(!latencyMode) await cdp.evaluate(off,await readFile(path.join(here,'probe.js'),'utf8'));
  const tabId=await cdp.evaluate(sw,`(async()=>(await chrome.tabs.query({})).find(x=>x.url===${JSON.stringify(site)} || x.active).id)()`);
  if (latencyMode) {
    results.bundleSha256={};
    for(const file of ['offscreen.js','detector-worker.js','sw.js','tap.js']) {
      results.bundleSha256[file]=createHash('sha256').update(await readFile(path.join(extension,file))).digest('hex');
    }
    results.loopback=await latencyTrial({cdp,sw,off,player,tabId,pid:browser.pid,here,scratch,mode:latencyMode});
  } else {
  const rpc=(type,extra={})=>cdp.evaluate(off,`chrome.runtime.sendMessage(${JSON.stringify({dest:'sw',type,tabId,...extra})})`);
  const settings=(await rpc('read')).value.settings;
  await rpc('settings',{settings:{...settings,guard:true}});
  results.guardOn = (await rpc('read')).value.settings.guard;
  const toggle=await rpc('toggle');
  results.attempts.push({activation:toggle});
  if (!toggle.value?.active) throw Error('Capture start: '+JSON.stringify(toggle));
  await until(()=>cdp.evaluate(off,'qa.ready || (qa.error && (()=>{throw Error(qa.error)})())'), 'bundled classifier ready',20000);
  // Use clocks maintained by Chromium for the actual source and output devices.
  // Each reference timestamp is taken AFTER the marker to avoid extrapolating a large interval.
  const markers=[];
  await wait(1200);
  for (let n=0;n<(finalProbe?0:7);n++) {
    const index=await cdp.evaluate(off,'qa.blocks.length');
    const p=await cdp.evaluate(player,'pulse()');
    await wait(410);
    const endClock=await cdp.evaluate(player,'clockStamp()');
    sourceClocks.push(endClock);
    const block=await cdp.evaluate(off,`qa.blocks.slice(${index}).find(b=>b.first>=0)`);
    if (!block) {markers.push({miss:true});continue;}
    const referenceWall= endClock.wallMs + p.startMs-endClock.contextMs;
    const destWall=block.outputWallMs + block.tMs + block.first*1000/block.sampleRate-block.outputClockMs;
    markers.push({sourceStartMs:p.startMs,referenceWall,destWall,addedMs:destWall-referenceWall,
      offsetFromPreCaptureMs:destWall-(baseline.wallMs+p.startMs-baseline.contextMs), outputBlock:block});
  }
  const latencies=markers.map(m=>m.addedMs).filter(Number.isFinite);
  if(!finalProbe) results.latency={preDelayMs:0,markers,sourceClocks,
    medianAddedMs:latencies.length?median(latencies):null,
    caveat:'Browser output-clock differential. Physical speaker latency is outside this measurement. A run without a progressing output clock is inconclusive.'};
  // Steady input permits measurement of the actual safe gain from post-gain samples.
  await cdp.evaluate(player, 'constant.offset.value = .2');
  await wait(1500);
  const baselineRms=await cdp.evaluate(off,'qa.blocks.slice(-10).map(b=>b.rms)');
  const killed=await cdp.evaluate(off,'(()=>{const ms=performance.now(); qa.worker.terminate(); return ms;})()');
  await wait(1190);
  const fault=await cdp.evaluate(off,`({cmd:qa.commands.find(c=>c.ms>=${killed} && c.value===.2),blocks:qa.blocks.filter(b=>b.received>=${killed}).map(b=>({rms:b.rms,ms:b.received}))})`);
  const normalRms=median(baselineRms);
  const safeBlock = fault.blocks.find(b=> Math.abs(b.rms/normalRms-.2)<=.02);
  results.workerKill={method:'Worker.terminate() from DevTools without signaling the engine. Production heartbeat handles the failure.',baselineRms:normalRms,
    safeTargetCommandMs:fault.cmd?fault.cmd.ms-killed:null, withinToleranceMs:safeBlock?safeBlock.ms-killed:null, tolerance:0.02, status:await rpc('read'), rmsAfter:fault.blocks};
  await cdp.evaluate(player,'constant.offset.value=0');
  await wait(4200);
  results.recovery=await rpc('read');
  if (fixture) {
    const activeSettings=structuredClone(settings);
    for(const r of Object.values(activeSettings.rules)) r.enabled=true;
    activeSettings.guard=true;
    await rpc('settings',{settings:activeSettings});
    const capture=process.env.HUSH_QA_RECORD==='1';
    const frames=path.join(scratch,'frames');
    if (capture) await mkdir(frames);
    await cdp.evaluate(player,'loopClip()');
    if (capture) await cdp.evaluate(off,'qa.record=[]');
    const start=Date.now(); let found=false; let foundRule=false; let count=0;
    do {
      const status=(await rpc('read')).value.status;
      const reason=status.reason;
      const t=(Date.now()-start)/1000;
      await cdp.evaluate(player,`document.querySelector('#status').textContent=${JSON.stringify(t.toFixed(1)+' s · Extension gain state · '+reason)}`);
      if((!found && reason !== 'pass' && reason !== 'fault') || (!foundRule && reason.startsWith('rule:'))) {
        results.duck={fixture:path.basename(fixture),status,elapsedMs:Date.now()-start};
        await screenshot(player,'local-duck.png');found=true;foundRule=reason.startsWith('rule:');
      }
      if(capture) {
        const {data}=await cdp.cmd('Page.captureScreenshot',{format:'jpeg',quality:80},player);
        await writeFile(path.join(frames,String(count++).padStart(5,'0')+'.jpg'),Buffer.from(data,'base64'));
      }
      await wait(100);
    } while(Date.now()-start < (capture?30000:5000));
    if(capture) {
      const duration=(Date.now()-start)/1000;
      const rate=await cdp.evaluate(off,'qa.ctx.sampleRate');
      const n=await cdp.evaluate(off,'qa.record.length');
      const chunks=[];
      for(let i=0;i<n;i+=100) {
        const batch=await cdp.evaluate(off,`qa.record.slice(${i},${Math.min(i+100,n)})`);
        chunks.push(...batch.map(b=>Buffer.from(b,'base64')));
      }
      const pcm=Buffer.concat(chunks);
      if(pcm.length<rate*2*29.5) throw Error('Incomplete post-gain recording');
      const raw=path.join(scratch,'post-gain.s16le');
      await writeFile(raw,pcm);
      execFileSync('ffmpeg',['-hide_banner','-loglevel','error','-y','-framerate',String(count/duration),'-i',path.join(frames,'%05d.jpg'),'-f','s16le','-ar',String(rate),'-ac','1','-i',raw,'-t','30','-r','15','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',path.join(evidence,'local-duck.mp4')],{windowsHide:true});
      results.recording={file:'local-duck.mp4',frames:count,captureDurationS:duration,recordedAudioS:pcm.length/2/rate,scope:'Real local test player target with live extension state overlay and post-gain audio; target-only screencast.'};
    }
  }
  results.classifier=await cdp.evaluate(off,'({detections:qa.detections.length,last:qa.detections.at(-1),error:qa.error??null})');
  if(finalProbe) {
    await cdp.evaluate(player,'constant.offset.value=.2');
    await wait(100);
    await cdp.evaluate(off,'qa.queueDetections=true');
    await until(()=>cdp.evaluate(off,'qa.queued.length>=2'),'two genuine queued classifier results',1500);
    const interrupted=await cdp.evaluate(off,`(()=>{
      const now=performance.now(), w=qa.worker;
      qa.tap.port.close();
      qa.tap.onprocessorerror.call(qa.tap,new ErrorEvent('processorerror',{message:'Intentional QA analysis tap failure'}));
      qa.queueDetections=false;
      const queued=qa.queued.splice(0);
      for(const data of queued) w.dispatchEvent(new MessageEvent('message',{data}));
      return {at:now,deliveredQueued:queued.map(x=>x.detection.tEndMs)};
    })()`);
    await wait(1800);
    const measures=await cdp.evaluate(off,`({target:qa.commands.at(-1),rms:qa.blocks.slice(-7).map(b=>b.rms),
      gainChangesAfterFault:qa.commands.filter(c=>c.ms>=${interrupted.at}).map(c=>c.value)})`);
    results.tapFault={method:'Closed the real tap port and directly invoked its production onprocessorerror callback with an injected ErrorEvent. Replayed two genuine delayed classifier messages after the transition. Native delivery is exercised separately through a real rejected worklet module load.',interrupted,measures,status:(await rpc('read')).value.status};
    results.stop={before:await cdp.evaluate(sw,'chrome.tabCapture.getCapturedTabs()')};
    void rpc('toggle').catch(()=>{});
    await until(async()=>{
      const tabs=await cdp.evaluate(sw,'chrome.tabCapture.getCapturedTabs()');
      return tabs.every(t=>t.tabId!==tabId || t.status==='stopped');
    },'stopped capture');
    results.stop.after=await cdp.evaluate(sw,'chrome.tabCapture.getCapturedTabs()');
    await until(async()=>(await cdp.evaluate(sw,"chrome.runtime.getContexts({contextTypes:['OFFSCREEN_DOCUMENT']})")).length===0,'offscreen teardown');
    results.stop.offscreenCount=0;
    results.stop.trackStops=[...trackStops];
    results.stop.sourceStillRunning=await cdp.evaluate(player,"ctx.state==='running'");
    await cdp.evaluate(sw,`chrome.offscreen.createDocument({url:'offscreen.html',reasons:['USER_MEDIA'],justification:'Local module failure verification.'})`);
    const setup=await cdp.attach(await cdp.target(t=>t.url.endsWith('/offscreen.html')));
    await cdp.cmd('Runtime.addBinding',{name:'hushTrackStopped'},setup);
    await cdp.evaluate(setup,await readFile(path.join(here,'probe.js'),'utf8'));
    await cdp.evaluate(setup,`(()=>{
      const load=Worklet.prototype.addModule;
      Worklet.prototype.addModule=function(){return load.call(this,'hush-qa-intentionally-missing.js');};
    })()`);
    const rpc2=type=>cdp.evaluate(setup,`chrome.runtime.sendMessage(${JSON.stringify({dest:'sw',tabId,type})})`);
    const activation=await rpc2('toggle');
    await cdp.evaluate(setup,'qa.meter=qa.ctx.createAnalyser();qa.gain.connect(qa.meter);true');
    await wait(1700);
    results.moduleFault={method:'Test-only DevTools substitution of the local module URL with a missing packaged resource. Native audioWorklet.addModule rejected during actual tab capture.',activation,
      status:(await rpc2('read')).value.status,
      observation:await cdp.evaluate(setup,`(()=>{const a=new Float32Array(qa.meter.fftSize);qa.meter.getFloatTimeDomainData(a);return {state:qa.ctx.state,gain:qa.gain.gain.value,rms:Math.sqrt(a.reduce((s,x)=>s+x*x,0)/a.length),command:qa.commands.at(-1)};})()`)};
    void rpc2('toggle').catch(()=>{});
    await until(async()=>(await cdp.evaluate(sw,'chrome.tabCapture.getCapturedTabs()')).every(t=>t.tabId!==tabId||t.status==='stopped'),'explicit stop after startup failure');
    results.moduleFault.stopped=await cdp.evaluate(sw,'chrome.tabCapture.getCapturedTabs()');
    results.offscreenSha256=createHash('sha256').update(await readFile(path.join(extension,'offscreen.js'))).digest('hex');
    results.zipSha256=createHash('sha256').update(await readFile(path.resolve(extension,'../selective-hush.zip'))).digest('hex');
    if(!fault.cmd || !safeBlock || safeBlock.ms-killed>1500 || results.recovery.value.status.reason==='fault' ||
      results.tapFault.status.reason!=='fault' || results.tapFault.status.error!=='tapProcessorError' ||
      measures.gainChangesAfterFault.some(v=>v!==.2) || Math.abs(median(measures.rms)/normalRms-.2)>.02 ||
      !trackStops.some(t=>t.kind==='audio' && t.state==='ended') ||
      !results.moduleFault.status.active || results.moduleFault.status.reason!=='fault' ||
      Math.abs(results.moduleFault.observation.rms/normalRms-.2)>.02) throw Error('Fault/stop regression assertion failed');
  } else await rpc('toggle').catch(()=>{});
  }
} catch(error) {
  results.error=String(error);
  process.exitCode=1;
} finally {
  await stopBrowser();server.close();
  results.consoleErrors=cdpErrors.slice(-10);
  try {
    const net=JSON.parse(await readFile(netPath,'utf8'));
    const requestTypes=net.constants.logEventTypes;
    const jobs=net.events.filter(e=>e.type===requestTypes.URL_REQUEST_START_JOB && e.params?.url);
    const extRequests=jobs.filter(e=>[e.params.initiator,e.params.url,e.params.network_isolation_key,e.params.site_for_cookies].some(f=>f && String(f).includes(extensionId))).map(e=>({url:e.params.url,initiator:e.params.initiator}));
    const cdpExtension=network.filter(e=>[e.url,e.initiator,e.document].some(s=>s?.includes(extensionId)));
    results.network={netLogRequestJobs:jobs.length, extensionRequests:extRequests, external:extRequests.filter(e=>urlClass(e.url)==='network'),
      cdpExtension:cdpExtension.map(({url,initiator})=>({url,initiator})), cdpExternal:cdpExtension.filter(e=>urlClass(e.url)==='network')};
  } catch(e){results.networkError=String(e);}
  const summary=latencyMode?'local-latency-'+latencyMode+'.json':finalProbe?'local-final.json':'local-qa.json';
  await writeFile(path.join(evidence,summary),JSON.stringify(results,null,2)+'\n');
  console.log(JSON.stringify({error:results.error,latency:results.loopback?.directCalibratedBrowserMs??results.latency?.medianAddedMs,killMs:results.workerKill?.withinToleranceMs,network:results.network?.external,ducks:results.duck?.status?.reason},null,2));
}
