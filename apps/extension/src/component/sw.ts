import '../sw';
import { COMPONENT_IDS, type ComponentId } from '../../../../packages/engine/src/component-contract';
import { levelsFromStorage, levelsKey, referencesKey, savedLevelsKey } from './state';

let writes = Promise.resolve();
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== 'local') return;
  const message: Record<string, unknown> = {dest: 'audio', type: 'componentOptions'};
  if (levelsKey in changes) message.levels = levelsFromStorage(changes[levelsKey].newValue);
  if (referencesKey in changes) message.references = changes[referencesKey].newValue ?? null;
  if ('levels' in message || 'references' in message) {
    void chrome.runtime.sendMessage(message).catch(() => {}); // Next capture reads persisted settings.
  }
});

async function edit(id: ComponentId, level: number) {
  if (!COMPONENT_IDS.includes(id) || typeof level !== 'number' || !Number.isFinite(level) || level < 0 || level > 1) {
    throw Error('invalidComponentLevel');
  }
  const saved = await chrome.storage.local.get([levelsKey, savedLevelsKey]);
  const levels = levelsFromStorage(saved[levelsKey]);
  levels[id] = level;
  const change: Record<string, unknown> = {[levelsKey]: levels};
  if (level < 1) change[savedLevelsKey] = {...saved[savedLevelsKey], [id]: level};
  await chrome.storage.local.set(change);
}

async function indicate(tabId: number, session: string, run: number) {
  const response = await chrome.runtime.sendMessage({dest:'audio', type:'status', tabId});
  const state = response?.value;
  if (!state?.editing || state.bypassed || state.sessionId !== session || state.editedRuns !== run) return;
  await Promise.all([chrome.action.setBadgeText({tabId,text:'−'}),
    chrome.action.setBadgeBackgroundColor({tabId,color:'#9a5c00'})]);
  const {settings, lang} = await chrome.storage.local.get(['settings', 'lang']);
  if (settings?.overlay === false) return;
  const message = {dest:'feedback-overlay', enabled:true, event:{key:session+'/'+run,
    text: lang === 'en' ? 'Reducing selected components' : '선택한 소리 성분 줄이는 중'}};
  const send = () => chrome.tabs.sendMessage(tabId, message, {frameId: 0});
  try { await send(); }
  catch {
    try {
      await chrome.scripting.executeScript({target:{tabId, frameIds:[0]}, files:['overlay.js']});
      await send();
    } catch { /* Restricted pages can still play captured audio. */ }
  }
}

chrome.runtime.onMessage.addListener((m, sender, respond) => {
  if (m?.dest !== 'component-sw' || sender.id !== chrome.runtime.id) return;
  if (sender.url === chrome.runtime.getURL('offscreen.html')) {
    if (m.type === 'options') {
      chrome.storage.local.get([levelsKey, referencesKey]).then(data => respond({
        levels: levelsFromStorage(data[levelsKey]), references: data[referencesKey] ?? null,
      }), () => respond({levels:{}, error:'componentSettingsUnavailable'}));
    } else if (m.type === 'feedback') {
      indicate(m.tabId, m.session, m.run).then(() => respond({}), () => respond({}));
    } else return;
    return true;
  }
  if (sender.url !== chrome.runtime.getURL('popup.html') || m.type !== 'edit') return;
  const job = writes.then(() => edit(m.id, m.level));
  writes = job.catch(() => {});
  job.then(() => respond({ok:true}), e => respond({ok:false, error:String(e)}));
  return true;
});
