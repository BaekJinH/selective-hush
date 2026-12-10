import ko from '../../_locales/ko/messages.json';
import en from '../../_locales/en/messages.json';
import sk from '../../selective/_locales/ko/messages.json';
import se from '../../selective/_locales/en/messages.json';
import {selectiveIdle,validGain,gainKey,type SelectiveStatus} from './state';

const $ = <T extends HTMLElement>(id:string) => document.getElementById(id) as T;
const language = $<HTMLSelectElement>('lang'), slider = $<HTMLInputElement>('component-gain');
const overlay = $<HTMLInputElement>('overlay'), compare = $<HTMLButtonElement>('compare');
const toggle = $<HTMLButtonElement>('toggle');
const strings:Record<string,Record<string,{message:string}>> = {ko:{...ko,...sk}, en:{...en,...se}};
const tr = (k:string) => strings[language.value][k].message;
let tabId:number, status:SelectiveStatus = selectiveIdle(), busy = false;
let saveTimer:ReturnType<typeof setTimeout>|undefined;

async function rpc(type:string,fields:object={}) {
  const r = await chrome.runtime.sendMessage({dest:'sw',type,tabId,...fields});
  if (!r?.ok) throw Error(r?.error || tr('captureError'));
  return r.value;
}
function showError(e:unknown) {const el=$('error'); el.hidden=false; el.textContent=String(e);}
function renderGain() {
  $('level').textContent = slider.value+'%';
  for (const button of document.querySelectorAll('button[data-gain]'))
    button.setAttribute('aria-pressed',String((button as HTMLElement).dataset.gain===slider.value));
}
function render() {
  document.documentElement.lang = language.value;
  for (const el of document.querySelectorAll<HTMLElement>('[data-t]')) el.textContent = tr(el.dataset.t!);
  toggle.disabled = busy;
  toggle.setAttribute('aria-checked',String(status.active));
  toggle.setAttribute('aria-label',tr(status.active?'stop':'activate'));
  compare.disabled = busy || !status.active || !status.ready || !!status.error;
  $('state').textContent = tr(status.error ? 'fault' : !status.active ? 'inactive' : !status.ready ? 'waiting' :
    status.bypassed ? 'comparing' : status.editing ? 'changing' : 'listening');
  $('count').textContent = tr('editedRuns').replace('{n}',String(status.editedRuns ?? 0));
  if (status.error) showError(status.error);
  renderGain();
}
function saveGain() {
  clearTimeout(saveTimer); saveTimer=undefined;
  return chrome.storage.local.set({[gainKey]:Number(slider.value)/100}).catch(showError);
}
function wireCompare() {
  let owner:number|'key'|undefined, port:chrome.runtime.Port|undefined;
  let heartbeat:ReturnType<typeof setInterval>|undefined;
  function clear() {owner=undefined; clearInterval(heartbeat); compare.setAttribute('aria-pressed','false');}
  function post(held:boolean) {try {port?.postMessage({tabId,held});} catch {clear();}}
  function release() {if (owner===undefined) return; clear(); post(false);}
  function press(id:NonNullable<typeof owner>) {
    if (owner!==undefined || compare.disabled) return;
    if (!port) {
      port = chrome.runtime.connect({name:'hush-compare'});
      port.onDisconnect.addListener(() => {port=undefined; clear();});
    }
    owner=id; compare.setAttribute('aria-pressed','true'); post(true);
    heartbeat = setInterval(()=>post(true),1000);
  }
  compare.onpointerdown = e => {if (e.isPrimary && e.button===0) {compare.setPointerCapture(e.pointerId);press(e.pointerId);}};
  compare.onlostpointercapture = compare.onpointerup = compare.onpointercancel = e => {if(owner===e.pointerId) release();};
  compare.onkeydown = e => {if (e.key===' ' || e.key==='Enter') {e.preventDefault(); if (!e.repeat) press('key');}};
  compare.onkeyup = e => {if (owner==='key' && (e.key===' '||e.key==='Enter')) release();};
  compare.onblur = release;
  window.addEventListener('blur',release);
  window.addEventListener('pagehide',release);
  document.addEventListener('visibilitychange',()=>{if(document.hidden) release();});
}
async function main() {
  const tab = (await chrome.tabs.query({active:true,currentWindow:true}))[0];
  if (tab?.id === undefined) throw Error(tr('noTab'));
  tabId=tab.id;
  const [saved,initial] = await Promise.all([chrome.storage.local.get(['lang',gainKey]),rpc('read')]);
  language.value = saved.lang==='en' ? 'en' : 'ko';
  slider.value = String(Math.round(validGain(saved[gainKey])*100));
  overlay.checked = initial.settings.overlay;
  status = initial.status;
  wireCompare(); render();
  let pendingRead = false;
  setInterval(async () => {
    if (busy || pendingRead) return;
    pendingRead = true;
    try {status=(await rpc('read')).status; render();}
    catch(e) {showError(e);}
    finally {pendingRead=false;}
  },350);
  toggle.onclick = async () => {
    busy=true; $('error').hidden=true; render();
    try {status=await rpc('toggle');} catch(e) {showError(e);} finally {busy=false; render();}
  };
  language.onchange = () => {render(); void chrome.storage.local.set({lang:language.value}).catch(showError);};
  overlay.onchange = () => {void rpc('settings',{settings:{overlay:overlay.checked}}).catch(showError);};
  slider.oninput = () => {renderGain(); clearTimeout(saveTimer); saveTimer=setTimeout(saveGain,65);};
  slider.onchange = () => {void saveGain();};
  for (const el of document.querySelectorAll<HTMLButtonElement>('button[data-gain]'))
    el.onclick = () => {slider.value=el.dataset.gain!; renderGain(); void saveGain();};
  chrome.storage.onChanged.addListener((changes,area) => {
    if (area==='local' && changes[gainKey] && !saveTimer) {
      slider.value=String(Math.round(validGain(changes[gainKey].newValue)*100)); renderGain();
    }
  });
}
void main().catch(showError);
