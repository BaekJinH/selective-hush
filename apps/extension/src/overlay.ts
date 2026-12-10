import type { OverlayMessage } from './overlay-bridge';

function installOverlay() {
  let host: HTMLElement | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let last: OverlayMessage['event'] = null;
  let startVideoSec: number | undefined;

  function hide() {
    clearTimeout(timer);
    host?.remove();
    host = undefined;
  }
  function currentVideoTime() {
    const videos = Array.from(document.querySelectorAll('video')).filter(v => !v.paused && !v.ended && v.readyState >= 2);
    const area = (v: HTMLVideoElement) => v.clientWidth * v.clientHeight;
    const video = videos.sort((a,b) => area(b) - area(a))[0];
    return video && Number.isFinite(video.currentTime) ? video.currentTime : undefined;
  }
  function show(text: string) {
    hide();
    host = document.createElement('div');
    host.setAttribute('data-selective-hush-feedback','');
    host.popover = 'manual';
    host.setAttribute('aria-hidden','true');
    host.inert = true;
    host.style.cssText = 'all:initial!important;position:fixed!important;inset:16px 16px auto auto!important;margin:0!important;pointer-events:none!important;z-index:2147483647!important;';
    const shadow = host.attachShadow({mode:'closed'});
    const style = document.createElement('style');
    style.textContent = ':host::backdrop{background:transparent!important;pointer-events:none!important}';
    const label = document.createElement('span');
    label.textContent = text;
    label.style.cssText = 'display:block;padding:6px 10px;border-radius:6px;background:rgba(24,28,30,.88);color:white;font:500 13px/1.4 system-ui,sans-serif;white-space:nowrap;pointer-events:none;';
    shadow.append(style, label);
    document.documentElement.append(host);
    host.showPopover(); // Top layer also covers a fullscreen video. Never focus the indicator.
    timer = setTimeout(hide, 1500);
  }
  document.addEventListener('fullscreenchange', () => {
    if (host?.isConnected) {
      if (host.matches(':popover-open')) host.hidePopover();
      host.showPopover();
    }
  });
  window.addEventListener('pagehide', () => { hide(); last = null; });
  chrome.runtime.onMessage.addListener((msg: OverlayMessage, sender, reply) => {
    if (sender.id !== chrome.runtime.id || msg?.dest !== 'feedback-overlay') return;
    if (!msg.enabled) hide();
    if (msg.event) {
      if (last?.key !== msg.event.key) startVideoSec = currentVideoTime();
      if (msg.enabled && (last?.key !== msg.event.key || last.text !== msg.event.text)) show(msg.event.text);
      last = msg.event;
      reply({videoTimeSec:startVideoSec});
    } else {
      last = null;
      reply({});
    }
  });
}

// Programmatic injections can race with navigation. Keep one listener per document.
const scope = globalThis as typeof globalThis & { hushFeedbackInstalled?:boolean };
if (!scope.hushFeedbackInstalled) { installOverlay(); scope.hushFeedbackInstalled = true; }
