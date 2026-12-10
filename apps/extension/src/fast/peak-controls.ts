import type { Settings, Status } from '../shared';
import ko from '../../fast/_locales/ko/messages.json';
import en from '../../fast/_locales/en/messages.json';

const ceilings = [.0625, .125, .25, .5, 10 ** (-3 / 20)];
const input = () => document.getElementById('peak-enabled') as HTMLInputElement;
const select = () => document.getElementById('peak-ceiling') as HTMLSelectElement;
const mute = () => document.getElementById('peak-mute') as HTMLInputElement;

export function renderPeakSettings(settings: Settings, lang: 'ko' | 'en'): void {
  const dictionary = lang === 'ko' ? ko : en;
  for (const el of document.querySelectorAll<HTMLElement>('[data-peak-t]')) {
    el.textContent = dictionary[el.dataset.peakT as keyof typeof ko].message;
  }
  input().checked = settings.peakEnabled !== false;
  const current = settings.peakCeiling ?? .25;
  const options = ceilings.includes(current) ? ceilings : [...ceilings, current].sort((a, b) => a - b);
  select().replaceChildren(...options.map(value => new Option(
    Math.round(20 * Math.log10(value)) + ' dBFS', String(value))));
  select().value = String(current);
  select().disabled = !input().checked;
  mute().checked = settings.peakMute === true;
  mute().disabled = !input().checked;
}

export function bindPeakControls(save: (patch: object) => Promise<void>): void {
  input().onchange = () => {
    select().disabled = !input().checked;
    mute().disabled = !input().checked;
    void save({peakEnabled:input().checked});
  };
  select().onchange = () => { void save({peakCeiling:Number(select().value)}); };
  mute().onchange = () => { void save({peakMute:mute().checked}); };
}

export function renderPeakStatus(status: Status, lang: 'ko' | 'en'): void {
  const dictionary = lang === 'ko' ? ko : en;
  const el = document.getElementById('peak-reading')!;
  el.hidden = !status.active || !input().checked;
  const reduction = status.bypassed ? 0 : status.peakReductionDb ?? 0;
  let reading = dictionary.peakStarting.message;
  if (status.bypassed) reading = dictionary.peakGain.message + ' 0.0 dB';
  else if (status.peakError) reading = mute().checked ? dictionary.peakFaultMuted.message : dictionary.peakFallback.message;
  else if (status.peakReady) reading = reduction >= 100 ? dictionary.peakMuted.message :
    dictionary.peakGain.message + ' ' + reduction.toFixed(1) + ' dB';
  el.dataset.fault = String(!!status.peakError && !status.bypassed);
  if (el.textContent !== reading) el.textContent = reading;
}
