import type { FeedbackEvent } from './shared';
import ko from '../_locales/ko/messages.json';
import en from '../_locales/en/messages.json';

export interface OverlayMessage {
  dest: 'feedback-overlay';
  enabled: boolean;
  event: { key: string; text: string } | null;
}

/** The service worker serializes deliveries per tab, including capture restarts. */
export async function syncOverlay(tabId: number, enabled: boolean, event: FeedbackEvent | null, sessionId?: string) {
  const key = event ? `${sessionId ?? ''}/${event.id}` : '';
  const message: OverlayMessage = {dest:'feedback-overlay', enabled, event:event ? {key, text:''} : null};
  if (enabled && event) {
    const {lang} = await chrome.storage.local.get('lang');
    const strings: Record<string,{message:string}> = lang === 'en' ? en : ko;
    const name = strings[event.reason.replace('rule:', '')].message;
    message.event = {key, text:`${name} · ${Math.round(event.level * 100)}%`};
  }
  // Only the captured tab's top frame. The user's toolbar grant expires on a
  // cross-origin navigation, so the optional overlay can fail independently.
  const send = () => chrome.tabs.sendMessage(tabId, message, {frameId:0});
  let response: {videoTimeSec?:number} | undefined;
  try {
    response = await send();
  } catch {
    if (!message.event) return;
    try {
      await chrome.scripting.executeScript({target:{tabId, frameIds:[0]}, files:['overlay.js']});
      response = await send();
    } catch { return; }
  }
  return response?.videoTimeSec;
}
