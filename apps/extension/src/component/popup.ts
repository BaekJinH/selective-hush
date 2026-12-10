import ko from '../../_locales/ko/messages.json';
import en from '../../_locales/en/messages.json';
import moreKo from '../../component/_locales/ko/messages.json';
import moreEn from '../../component/_locales/en/messages.json';
import { COMPONENT_IDS, type ComponentId } from '../../../../packages/engine/src/component-contract';
import { componentIdle, levelsFromStorage, levelsKey, savedLevelsKey } from './state';
import { installReferenceControls } from '../component-reference/controls';

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const language = $<HTMLSelectElement>('lang'), compare = $<HTMLButtonElement>('compare');
const toggle = $<HTMLButtonElement>('toggle'), overlay = $<HTMLInputElement>('overlay');
const strings: Record<string, Record<string, {message: string}>> = {ko:{...ko,...moreKo}, en:{...en,...moreEn}};
const tr = (key: string) => strings[language.value][key].message;
let tabId: number, status = componentIdle(), busy = false;
let levels = levelsFromStorage(undefined), remembered = levelsFromStorage({});
const rows = new Map<ComponentId, {check: HTMLInputElement; select: HTMLSelectElement; name: HTMLElement}>();

function showError(error: unknown) {
  const element = $('error');
  element.textContent = String(error);
  element.hidden = false;
}

async function rpc(type: string, fields: object = {}) {
  const result = await chrome.runtime.sendMessage({dest: 'sw', type, tabId, ...fields});
  if (!result?.ok) throw Error(result?.error ?? tr('captureError'));
  return result.value;
}

function renderStatus() {
  const key = status.error ? 'fault' : !status.active ? 'inactive' : !status.ready ? 'waiting' :
    status.bypassed ? 'comparing' : status.editing ? 'editing' : 'active';
  $('state').textContent = tr(key);
  if (status.error) showError(status.error);
  toggle.disabled = busy;
  toggle.setAttribute('aria-checked', String(status.active));
  toggle.setAttribute('aria-label', tr(status.active ? 'stop' : 'activate'));
  compare.disabled = busy || !status.ready || !!status.error;
}

function renderOptions() {
  for (const [id, row] of rows) {
    row.name.textContent = tr(id);
    const enabled = levels[id] < 1;
    const level = enabled ? levels[id] : remembered[id] < 1 ? remembered[id] : 0.15;
    row.check.checked = enabled;
    row.select.disabled = !enabled;
    row.select.setAttribute('aria-label', tr(id) + ' · ' + tr('level'));
    row.select.replaceChildren(...[...new Set([0, 0.15, 0.3, 0.5, 0.75, level])].sort((a, b) => a-b)
      .map(n => new Option(n === 0 ? tr('mute') : Math.round(n * 100) + '%', String(n))));
    row.select.value = String(level);
  }
}

function renderLanguage() {
  const lang = language.value === 'en' ? 'en' : 'ko';
  document.documentElement.lang = lang;
  for (const el of document.querySelectorAll<HTMLElement>('[data-t]')) el.textContent = tr(el.dataset.t!);
  renderStatus();
  renderOptions();
  installReferenceControls($('component-references'), lang);
}

async function edit(id: ComponentId, level: number) {
  levels[id] = level;
  if (level < 1) remembered[id] = level;
  renderOptions();
  try {
    const result = await chrome.runtime.sendMessage({dest:'component-sw', type:'edit', id, level});
    if (!result?.ok) throw Error(result?.error ?? tr('captureError'));
  } catch (error) {
    showError(error);
    const stored = await chrome.storage.local.get([levelsKey, savedLevelsKey]);
    levels = levelsFromStorage(stored[levelsKey]);
    remembered = levelsFromStorage(stored[savedLevelsKey] ?? {});
    renderOptions();
  }
}

function installRows() {
  for (const id of COMPONENT_IDS) {
    const row = document.createElement('div'), label = document.createElement('label');
    const check = document.createElement('input'), select = document.createElement('select');
    const name = document.createElement('span');
    row.className = 'component-row';
    check.type = 'checkbox'; check.id = 'component-' + id; select.id = 'level-' + id;
    label.append(check, name); row.append(label, select); $('components').append(row);
    rows.set(id, {check, select, name});
    check.onchange = () => { void edit(id, check.checked ? Number(select.value) : 1); };
    select.onchange = () => { void edit(id, Number(select.value)); };
  }
}

function wireCompare() {
  let held: number | 'key' | undefined, port: chrome.runtime.Port | undefined;
  let heartbeat: ReturnType<typeof setInterval> | undefined;
  function clear() { held = undefined; clearInterval(heartbeat); compare.setAttribute('aria-pressed', 'false'); }
  function post(value: boolean) { try { port?.postMessage({tabId, held:value}); } catch { clear(); } }
  function release() { if (held !== undefined) { clear(); post(false); } }
  function press(owner: number | 'key') {
    if (held !== undefined || compare.disabled) return;
    if (!port) {
      port = chrome.runtime.connect({name:'hush-compare'});
      port.onDisconnect.addListener(() => { port = undefined; clear(); });
    }
    held = owner;
    compare.setAttribute('aria-pressed', 'true');
    post(true); heartbeat = setInterval(() => post(true), 1000);
  }
  compare.onpointerdown = e => { if (e.isPrimary && e.button === 0) { compare.setPointerCapture(e.pointerId); press(e.pointerId); } };
  compare.onlostpointercapture = compare.onpointerup = compare.onpointercancel = e => { if (held === e.pointerId) release(); };
  compare.onkeydown = e => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); if (!e.repeat) press('key'); } };
  compare.onkeyup = e => { if (held === 'key' && (e.key === ' ' || e.key === 'Enter')) release(); };
  compare.onblur = release;
  window.addEventListener('blur', release);
  window.addEventListener('pagehide', release);
  document.addEventListener('visibilitychange', () => { if (document.hidden) release(); });
}

async function main() {
  const tab = (await chrome.tabs.query({active:true, currentWindow:true}))[0];
  if (tab?.id === undefined) throw Error(tr('noTab'));
  tabId = tab.id;
  installRows();
  wireCompare();
  let changed = false;
  chrome.storage.onChanged.addListener((delta, area) => {
    if (area !== 'local') return;
    if (levelsKey in delta || savedLevelsKey in delta) {
      changed = true;
      if (levelsKey in delta) levels = levelsFromStorage(delta[levelsKey].newValue);
      if (savedLevelsKey in delta) remembered = levelsFromStorage(delta[savedLevelsKey].newValue ?? {});
      renderOptions();
    }
  });
  const [saved, initial] = await Promise.all([chrome.storage.local.get(['lang',levelsKey,savedLevelsKey]), rpc('read')]);
  language.value = saved.lang === 'en' ? 'en' : 'ko';
  if (!changed) {
    levels = levelsFromStorage(saved[levelsKey]);
    remembered = levelsFromStorage(saved[savedLevelsKey] ?? {});
  }
  overlay.checked = initial.settings.overlay;
  status = initial.status;
  renderLanguage();
  language.onchange = () => { renderLanguage(); void chrome.storage.local.set({lang:language.value}).catch(showError); };
  overlay.onchange = () => { void rpc('settings', {settings:{overlay:overlay.checked}}).catch(showError); };
  toggle.onclick = async () => {
    busy = true; $('error').hidden = true; renderStatus();
    try { status = await rpc('toggle'); }
    catch (error) { showError(error); }
    finally { busy = false; renderStatus(); }
  };
  let pending = false;
  setInterval(async () => {
    if (busy || pending) return;
    pending = true;
    try { status = (await rpc('read')).status; renderStatus(); }
    catch (error) { showError(error); }
    finally { pending = false; }
  }, 350);
}

void main().catch(showError);
