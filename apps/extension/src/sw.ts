import { idle, sanitize, type Status } from './shared';
import { BadgeHold } from './feedback-events';
import { syncOverlay } from './overlay-bridge';

const offscreenUrl = 'offscreen.html';
const hasOffscreen = async () => (await chrome.runtime.getContexts({
  contextTypes: [chrome.runtime.ContextType.OFFSCREEN_DOCUMENT],
  documentUrls: [chrome.runtime.getURL(offscreenUrl)]
})).length > 0;
const readSettings = async () => sanitize((await chrome.storage.local.get('settings')).settings);
let pending = Promise.resolve();
function serialize<T>(task: () => Promise<T>): Promise<T> {
  const result = pending.then(task);
  pending = result.then(() => {}, () => {});
  return result;
}
async function rpc(type: string, tabId?: number, fields: object = {}) {
  FAST_PREVIEW: if (type === 'start') {
    const {fastExtraSounds} = await chrome.storage.local.get('fastExtraSounds');
    fields = {...fields, fastExtraSounds};
  }
  const response = await chrome.runtime.sendMessage({dest: 'audio', type, tabId, ...fields});
  if (!response?.ok) throw new Error(response?.error || 'audioUnavailable');
  return response.value;
}
async function current(tabId: number): Promise<Status> {
  return await hasOffscreen() ? await rpc('status', tabId) : idle();
}
FAST_PREVIEW: chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== 'local' || !changes.fastExtraSounds) return;
  void serialize(async () => {
    if (await hasOffscreen()) {
      const {fastExtraSounds} = await chrome.storage.local.get('fastExtraSounds');
      await rpc('extraSettings', undefined, {fastExtraSounds});
    }
  }).catch(() => {});
});
type BadgeState = {hold:BadgeHold; timer?:ReturnType<typeof setTimeout>};
const badges = new Map<number,BadgeState>();
type OverlayLane = {key?:string; session?:string; highId:number; pending:Promise<void>};
const overlays = new Map<number,OverlayLane>();
function forwardOverlay(tabId:number,status:Status,enabled:boolean) {
  const lane:OverlayLane = overlays.get(tabId) ?? {highId:0,pending:Promise.resolve()};
  const tracking = status.active && !status.bypassed && status.reason !== 'fault' && !status.error;
  const show = enabled && tracking;
  const event = tracking ? status.currentEvent : null;
  const key = [status.sessionId,show,event?.id,event?.reason,event?.level].join('/');
  if (lane.key === key) return;
  if (lane.session !== status.sessionId) lane.highId = 0;
  const first = !!event && event.id > lane.highId;
  if (status.currentEvent) lane.highId = Math.max(lane.highId,status.currentEvent.id);
  lane.session = status.sessionId;
  lane.key = key;
  overlays.set(tabId,lane);
  // Page injection may be slow or disallowed. Keep that work off the audio
  // command and toolbar queues, while delivering page events in order.
  lane.pending = lane.pending.then(async () => {
    const seconds = await syncOverlay(tabId,show,event,status.sessionId);
    if (first && event && typeof seconds === 'number' && Number.isFinite(seconds)) {
      await rpc('videoTime',tabId,{sessionId:status.sessionId,eventId:event.id,seconds});
    }
  }).catch(() => {}).finally(() => {
    if (!status.active && lane.key === key) overlays.delete(tabId);
  });
}
async function paint(tabId: number, status: Status) {
  const fault = status.reason === 'fault' || !!status.error;
  const state:BadgeState = badges.get(tabId) ?? {hold:new BadgeHold()};
  clearTimeout(state.timer);
  const {visible:duck,remaining,fresh} = state.hold.update(status,Date.now());
  if (status.active) badges.set(tabId,state); else badges.delete(tabId);
  if (remaining) state.timer = setTimeout(() => {
    void serialize(async () => {
      if (badges.get(tabId) === state) await paint(tabId,await current(tabId));
    }).catch(() => {});
  },remaining);
  const text = fault ? '!' : status.active ? (duck ? '▼' : '●') : '';
  await Promise.all([
    chrome.action.setBadgeText({tabId, text}),
    chrome.action.setBadgeBackgroundColor({tabId, color: fault ? '#b83d3e' : duck ? '#9a5c00' : '#26765d'}),
    chrome.action.setTitle({tabId,title:chrome.i18n.getMessage(fault?'fault':status.active?'settings':'activate')}),
    chrome.action.setPopup({tabId, popup: status.active || status.error ? 'popup.html' : ''})
  ]);
  if (fresh) state.hold.paintedAt(Date.now());
  forwardOverlay(tabId,status,(await readSettings()).overlay);
}
async function closeIfEmpty() {
  if (await hasOffscreen() && await rpc('count') === 0) await chrome.offscreen.closeDocument();
}
async function toggle(tabId: number) {
  if (!await hasOffscreen()) await chrome.offscreen.createDocument({
    url: offscreenUrl, reasons:[chrome.offscreen.Reason.USER_MEDIA], justification:'Process and play the selected tab audio locally.'
  });
  try {
    if ((await rpc('status', tabId)).active) await rpc('stop',tabId);
    else {
      if (await rpc('count') >= 3) throw new Error('limit');
      const streamId = await new Promise<string>((resolve,reject) =>
        chrome.tabCapture.getMediaStreamId({targetTabId:tabId}, id => {
          if (chrome.runtime.lastError) reject(new Error(chrome.runtime.lastError.message));
          else resolve(id);
        }));
      await rpc('start',tabId,{streamId, settings:await readSettings()});
    }
    const status = await current(tabId);
    await chrome.storage.session.remove('error'+tabId);
    await paint(tabId,status);
    return status;
  } finally { await closeIfEmpty(); }
}
async function toggleWithError(tabId:number) {
  try { return await toggle(tabId); } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    await chrome.storage.session.set({['error'+tabId]: message});
    const status = { ...await current(tabId), error: message };
    await paint(tabId,status);
    return status;
  }
}
chrome.action.onClicked.addListener(tab => {
  if (tab.id === undefined) return;
  const tabId = tab.id;
  void serialize(async () => {
    await toggleWithError(tabId);
    // Subsequent clicks on this tab open settings without interrupting audio.
    await chrome.action.openPopup().catch(() => {});
  });
});
chrome.tabs.onRemoved.addListener(tabId => { void serialize(async () => {
  clearTimeout(badges.get(tabId)?.timer);
  badges.delete(tabId);
  overlays.delete(tabId);
  for (const [port,hold] of comparisons) if (hold.tabId === tabId) {
    cancelledPorts.add(port);
    comparisons.delete(port);
  }
  await chrome.storage.session.remove('error'+tabId);
  if (await hasOffscreen()) { await rpc('stop',tabId); await closeIfEmpty(); }
}); });
type CompareHold = {tabId:number; windowId:number};
const comparisons = new Map<chrome.runtime.Port,CompareHold>();
// A heartbeat from a backgrounded popup must not reacquire an interrupted
// comparison. A release and a new physical press can acquire it again.
const cancelledPorts = new WeakSet<chrome.runtime.Port>();
async function releasePort(port:chrome.runtime.Port) {
  const held = comparisons.get(port);
  if (!held) return;
  comparisons.delete(port);
  if ([...comparisons.values()].some(other => other.tabId === held.tabId)) return;
  if (await hasOffscreen()) await rpc('compare',held.tabId,{held:false});
}
chrome.runtime.onConnect.addListener(port => {
  if (port.name !== 'hush-compare' || port.sender?.url !== chrome.runtime.getURL('popup.html')) return;
  port.onMessage.addListener(m => {
    void serialize(async () => {
      if (!m || m.held !== true) {
        cancelledPorts.delete(port);
        return releasePort(port);
      }
      if (cancelledPorts.has(port)) return;
      if (!Number.isInteger(m.tabId) || m.tabId < 0) return;
      const binding = comparisons.get(port);
      if (!binding || binding.tabId !== m.tabId) {
        await releasePort(port);
        const tab = await chrome.tabs.get(m.tabId);
        if (!tab.active || !(await current(m.tabId)).active) return;
        comparisons.set(port,{tabId:m.tabId,windowId:tab.windowId});
      }
      await rpc('compare',m.tabId,{held:true});
    }).catch(() => {});
  });
  port.onDisconnect.addListener(() => { void serialize(() => releasePort(port)).catch(() => {}); });
});
chrome.tabs.onActivated.addListener(tab => {
  void serialize(async () => {
    for (const [port,hold] of comparisons) {
      if (hold.windowId === tab.windowId && hold.tabId !== tab.tabId) {
        cancelledPorts.add(port);
        await releasePort(port);
      }
    }
  }).catch(() => {});
});
chrome.windows.onFocusChanged.addListener(windowId => {
  void serialize(async () => {
    for (const [port,hold] of comparisons) if (hold.windowId !== windowId) {
      cancelledPorts.add(port);
      await releasePort(port);
    }
  }).catch(() => {});
});
chrome.runtime.onMessage.addListener((m, sender, respond) => {
  if (m.dest !== 'sw' || sender.id !== chrome.runtime.id) return;
  serialize(async () => {
    if (m.type === 'changed') {
      if (sender.url !== chrome.runtime.getURL(offscreenUrl)) return;
      const latest = await current(m.tabId);
      const status:Status = m.status;
      if (!status || status.sessionId !== latest.sessionId) return;
      await paint(m.tabId,status).catch(() => {}); // The tab may already have closed.
      if (!status.active) await closeIfEmpty();
      return;
    }
    if (m.type === 'toggle') return await toggleWithError(m.tabId);
    if (m.type === 'read') {
      const status = await current(m.tabId);
      const key = 'error'+m.tabId;
      return {settings:await readSettings(), status:{...status,error:status.error || (await chrome.storage.session.get(key))[key]}};
    }
    if (m.type === 'settings') {
      const current = await readSettings();
      const patch = m.settings ?? {};
      const rules = {...current.rules};
      for (const id of Object.keys(rules) as (keyof typeof rules)[]) {
        if (patch.rules?.[id]) rules[id] = {...rules[id],...patch.rules[id]};
      }
      const settings = sanitize({...current,...patch,rules});
      await chrome.storage.local.set({settings});
      if (await hasOffscreen()) {
        await rpc('settings',undefined,{settings});
        if (current.overlay !== settings.overlay) {
          const ids:number[] = await rpc('tabIds');
          for (const id of ids) forwardOverlay(id,await rpc('status',id),settings.overlay);
        }
      }
    }
  }).then(value => respond({ok:true,value}), e => respond({ok:false,error:String(e)}));
  return true;
});

