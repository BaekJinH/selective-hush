import { CLASS_IDS, type ClassId } from '@selective-hush/engine';
import { defaults, presetRules, tiers, type Preset, type Settings, type Status, idle } from '../shared';
import ko from '../../_locales/ko/messages.json';
import en from '../../_locales/en/messages.json';
import { bindPeakControls, renderPeakSettings, renderPeakStatus } from '../fast/peak-controls';
import { installExtraSoundControls } from '../extra-sounds/controls';

const $ = <T extends HTMLElement>(id:string) => document.getElementById(id) as T;
let lang:'ko'|'en'='ko', tabId:number;
let settings=defaults(), status:Status=idle(), busy=false, localError='';
const tr = (key:string):string => ((lang==='ko'?ko:en) as Record<string,{message:string}>)[key]?.message ?? key;
const text = (el:HTMLElement, value:string) => { if(el.textContent!==value) el.textContent=value; };
const option = (value:string,label:string) => new Option(label,value);
async function rpc(type:string, fields:object={}) {
  const r = await chrome.runtime.sendMessage({dest:'sw',type,tabId,...fields});
  if (!r?.ok) throw new Error(r?.error || tr('fault'));
  return r.value;
}
function showError(e:unknown) { localError=String(e); const el=$('error'); el.hidden=false; text(el,localError); }
let lastSessionView = '';
function renderSession() {
  const key = JSON.stringify([lang, status.counts, status.events, status.guardCount]);
  if (key === lastSessionView) return;
  lastSessionView = key;
  const counts = $('session-counts');
  const counter = (id: string, n: number) => {
    const group=document.createElement('div'), name=document.createElement('dt'), number=document.createElement('dd');
    group.dataset.class=id;
    name.textContent=tr(id);
    number.textContent=String(n);
    group.append(name,number);
    return group;
  };
  counts.replaceChildren(...CLASS_IDS.map(id => counter(id,status.counts[id] ?? 0)));
  if (status.guardCount) counts.append(counter('transient',status.guardCount));
  const items = status.events.map(event => {
    const item=document.createElement('li'), name=document.createElement('span'), time=document.createElement('span');
    name.textContent=tr(event.reason.replace('rule:',''))+' · '+Math.round(event.level*100)+'%';
    if (event.videoTimeSec !== undefined) {
      const seconds=Math.max(0,Math.floor(event.videoTimeSec));
      time.textContent=tr('videoTime')+' '+Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
    } else {
      time.textContent=tr('localTime')+' '+new Date(event.at).toLocaleTimeString(lang==='ko'?'ko-KR':'en-GB',{hour12:false});
    }
    item.append(name,time);
    return item;
  });
  if (!items.length) {
    const empty=document.createElement('li');
    empty.textContent=tr('noAction');
    items.push(empty);
  }
  $('recent-events').replaceChildren(...items);
}
function setupCompare() {
  const button=$<HTMLButtonElement>('compare');
  button.setAttribute('aria-describedby','compare-help');
  let port:chrome.runtime.Port | undefined;
  let heldBy:number|'keyboard'|undefined;
  let heartbeat:ReturnType<typeof setInterval> | undefined;
  function reset() {
    heldBy=undefined;
    clearInterval(heartbeat);
    button.setAttribute('aria-pressed','false');
  }
  function post(held:boolean) {
    try { port?.postMessage({tabId,held}); }
    catch { reset(); }
  }
  function release() {
    if (heldBy===undefined) return;
    reset();
    post(false);
  }
  function press(owner:number|'keyboard') {
    if (button.disabled || heldBy!==undefined) return;
    if (!port) {
      port=chrome.runtime.connect({name:'hush-compare'});
      port.onDisconnect.addListener(()=>{port=undefined;reset();});
    }
    heldBy=owner;
    button.setAttribute('aria-pressed','true');
    post(true);
    heartbeat=setInterval(()=>post(true),1000);
  }
  button.onpointerdown=e=>{
    if (!e.isPrimary || e.button!==0) return;
    button.setPointerCapture(e.pointerId);
    press(e.pointerId);
  };
  const pointerEnd=(e:PointerEvent)=>{if(heldBy===e.pointerId)release();};
  button.onpointerup=button.onpointercancel=button.onlostpointercapture=pointerEnd;
  button.onkeydown=e=>{
    if (e.key!==' ' && e.key!=='Enter') return;
    e.preventDefault();
    if (!e.repeat) press('keyboard');
  };
  button.onkeyup=e=>{if((e.key===' ' || e.key==='Enter') && heldBy==='keyboard'){e.preventDefault();release();}};
  button.oncontextmenu=e=>e.preventDefault();
  button.onblur=release;
  window.addEventListener('blur',release);
  window.addEventListener('pagehide',release);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)release();});
}
function showStatus() {
  FAST_PREVIEW: renderPeakStatus(status, lang);
  const key=status.reason==='fault'?'fault':status.bypassed?'comparing':status.currentEvent?'duck':status.active?'active':'inactive';
  text($('state'),tr(key));
  $<HTMLButtonElement>('compare').disabled=!status.active || status.reason==='fault' || busy;
  renderSession();
  const toggle=$<HTMLButtonElement>('toggle');
  toggle.disabled=busy;
  toggle.setAttribute('aria-checked',String(status.active));
  toggle.setAttribute('aria-label',tr(status.active?'stop':'activate'));
  let last=tr('noAction');
  if(status.last) {
    const {reason,level,at}=status.last;
    const time=new Date(at).toLocaleTimeString(lang==='ko'?'ko-KR':'en-GB',{hour12:false});
    const name=tr(reason.replace('rule:',''));
    last=tr(level===0?'lastMute':'lastReduce').replace('{name}',name).replace('{level}',String(Math.round(level*100))).replace('{time}',time);
  }
  text($('last'),last);
  $('error').hidden=!status.error && !localError;
  if(localError) text($('error'),localError);
  else if(status.error) text($('error'),status.error==='limit'?tr('limit'):tr('captureError')+' · '+status.error);
}
function markCustom() { settings.preset='custom'; $<HTMLSelectElement>('preset').value='custom'; }
async function save(patch:object) {
  try {await rpc('settings',{settings:patch});localError='';}
  catch(e){showError(e);const saved=await rpc('read');settings=saved.settings;render();}
}
function row(id:ClassId) {
  const r=settings.rules[id], box=document.createElement('div');
  box.className='rule';
  const label=document.createElement('label'), on=document.createElement('input');
  on.type='checkbox';on.checked=r.enabled;
  label.append(on,document.createTextNode(tr(id)));
  const action=document.createElement('select'), sensitivity=document.createElement('select');
  action.setAttribute('aria-label',tr(id)+' · '+tr('action')); sensitivity.setAttribute('aria-label',tr(id)+' · '+tr('sensitivity'));
  action.append(option('reduce',tr('reduce')),option('mute',tr('mute'))); action.value=r.action;
  for(const tier of tiers) sensitivity.add(option(tier,tr(tier)));
  sensitivity.value=r.sensitivity;
  const line=document.createElement('div'), slider=document.createElement('input'), output=document.createElement('output');
  line.className='range'; slider.type='range';slider.min='0';slider.max='100';slider.value=String(Math.round(r.level*100));
  slider.setAttribute('aria-label',tr(id)+' · '+tr('level'));output.textContent=slider.value+'%';line.append(slider,output);
  const sync=()=>{action.disabled=sensitivity.disabled=slider.disabled=!on.checked;line.hidden=action.value==='mute'||!on.checked;};
  sync();
  const change=(key:keyof typeof r)=>{markCustom();void save({preset:'custom',rules:{[id]:{[key]:r[key]}}});};
  on.onchange=()=>{r.enabled=on.checked;sync();change('enabled');};
  action.onchange=()=>{r.action=action.value==='mute'?'mute':'reduce';sync();change('action');};
  sensitivity.onchange=()=>{r.sensitivity=tiers[sensitivity.selectedIndex];change('sensitivity');};
  slider.oninput=()=>text(output,slider.value+'%');
  slider.onchange=()=>{r.level=Number(slider.value)/100;change('level');};
  box.append(label,action,sensitivity,line);
  return box;
}
function render() {
  document.documentElement.lang=lang;
  FAST_PREVIEW: renderPeakSettings(settings, lang);
  for(const el of document.querySelectorAll<HTMLElement>('[data-t]')) text(el,tr(el.dataset.t!));
  $<HTMLSelectElement>('lang').value=lang;
  const preset=$<HTMLSelectElement>('preset');preset.replaceChildren(...['startle','chewingOnly','pets','custom'].map(k=>option(k,tr(k))));preset.value=settings.preset;
  $('rules').replaceChildren(...CLASS_IDS.map(row));$('rules').setAttribute('aria-label',tr('sound'));
  $<HTMLInputElement>('guard').checked=settings.guard;
  $<HTMLInputElement>('overlay').checked=settings.overlay;
  const delay=$<HTMLInputElement>('delay');delay.value=String(settings.preDelayMs);delay.setAttribute('aria-label',tr('delay'));text($('delayValue'),delay.value+' ms');
  showStatus();
}
async function main() {
  const tab=(await chrome.tabs.query({active:true,currentWindow:true}))[0];
  if(tab?.id===undefined) throw new Error(tr('noTab'));
  tabId=tab.id;
  setupCompare();
  lang=(await chrome.storage.local.get('lang')).lang==='en'?'en':'ko';
  const initial=await rpc('read');settings=initial.settings;status=initial.status;render();
  FAST_PREVIEW: {
    bindPeakControls(save);
    await installExtraSoundControls($('extra-sounds'));
  }
  $('toggle').onclick=async()=>{busy=true;localError='';showStatus();try{status=await rpc('toggle');}catch(e){showError(e);}finally{busy=false;showStatus();}};
  $<HTMLSelectElement>('lang').onchange=async e=>{lang=(e.target as HTMLSelectElement).value==='en'?'en':'ko';render();await chrome.storage.local.set({lang});};
  $<HTMLSelectElement>('preset').onchange=e=>{settings.preset=(e.target as HTMLSelectElement).value as Preset;if(settings.preset!=='custom')settings.rules=presetRules(settings.preset);render();void save({preset:settings.preset,rules:settings.rules});};
  $<HTMLInputElement>('guard').onchange=e=>{settings.guard=(e.target as HTMLInputElement).checked;void save({guard:settings.guard});};
  $<HTMLInputElement>('overlay').onchange=e=>{settings.overlay=(e.target as HTMLInputElement).checked;void save({overlay:settings.overlay});};
  const delay=$<HTMLInputElement>('delay');delay.oninput=()=>text($('delayValue'),delay.value+' ms');delay.onchange=()=>{settings.preDelayMs=Number(delay.value);void save({preDelayMs:settings.preDelayMs});};
  chrome.storage.onChanged.addListener((changes,area)=>{
    if(area==='local' && changes.settings?.newValue){settings=changes.settings.newValue;render();}
  });
  const poll=async()=>{try{if(!busy){const r=await rpc('read');status=r.status;showStatus();}}catch(e){showError(e);}setTimeout(poll,500);};
  setTimeout(poll,500);
}
main().catch(showError);
