// Reuse the tab-capture lifecycle and the compare port bound to the active
// tab/window. This variant owns separate settings, feedback and audio output.
import '../sw';
import { gainKey, validGain, type SelectiveStatus } from './state';
import type { OverlayMessage } from '../overlay-bridge';

async function storedGain() {return validGain((await chrome.storage.local.get(gainKey))[gainKey]);}

chrome.storage.onChanged.addListener((changes,area) => {
  if (area === 'local' && changes[gainKey]) {
    void chrome.runtime.sendMessage({dest:'audio',type:'selectiveGain',gain:validGain(changes[gainKey].newValue)}).catch(() => {});
  }
});

async function feedback(tabId:number) {
  const reply = await chrome.runtime.sendMessage({dest:'audio',type:'status',tabId});
  const state:SelectiveStatus|undefined = reply?.value;
  if (!state?.active || !state.editing || state.bypassed || state.targetGain === 1 || state.error) return;
  const boosting = state.targetGain > 1;
  await Promise.all([
    chrome.action.setBadgeText({tabId,text:boosting ? '+' : '−'}),
    chrome.action.setBadgeBackgroundColor({tabId,color:'#9a5c00'})
  ]);
  const {settings,lang} = await chrome.storage.local.get(['settings','lang']);
  if (settings?.overlay === false) return;
  const level = Math.round(state.targetGain*100);
  const text = lang === 'en' ? `Estimated gunshot · set to ${level}%` : `총성 추정 성분 · 설정 ${level}%`;
  const msg:OverlayMessage = {dest:'feedback-overlay',enabled:true,
    event:{key:state.sessionId+'/'+state.editedRuns,text}};
  const send = () => chrome.tabs.sendMessage(tabId,msg,{frameId:0});
  try {await send();}
  catch {
    try {
      await chrome.scripting.executeScript({target:{tabId,frameIds:[0]},files:['overlay.js']});
      await send();
    } catch { /* restricted pages still retain the audio adjustment */ }
  }
}
chrome.runtime.onMessage.addListener((m,sender,respond) => {
  if (m?.dest !== 'selective-sw' || sender.id !== chrome.runtime.id ||
      sender.url !== chrome.runtime.getURL('offscreen.html')) return;
  const result = m.type === 'gain' ? storedGain().then(gain => ({gain})) : feedback(m.tabId);
  result.then(value => respond(value ?? {}), () => respond({}));
  return true;
});
