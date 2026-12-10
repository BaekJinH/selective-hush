import { readReferences, type SoundReference } from '../../../../packages/engine/src/reference-mask';
import { editReferences, referenceKey } from './store';

type Lang = 'ko'|'en';
const messages = {
  ko: {title:'내 예시 소리', add:'예시 등록', level:'남길 음량', mute:'음소거', remove:'삭제', failed:'예시 설정을 저장하거나 열지 못했습니다.'},
  en: {title:'My sound examples', add:'Add an example', level:'Level to retain', mute:'Mute', remove:'Remove', failed:'Could not open or save your examples.'},
};
const activeViews = new WeakMap<HTMLElement,(lang: Lang) => void>();

export function installReferenceControls(container: HTMLElement, language: Lang): void {
  const existing = activeViews.get(container);
  if (existing) { existing(language); return; }
  const title = document.createElement('h3'), rows = document.createElement('div');
  const open = document.createElement('button'), error = document.createElement('p');
  open.type = 'button'; open.id = 'ref-open';
  error.setAttribute('role','alert'); error.hidden = true;
  container.append(title, rows, open, error);
  let lang = language, records: SoundReference[] = [], revision = 0;
  const fail = () => {error.hidden = false; error.textContent = messages[lang].failed;};
  const edit = (id: string, change: Partial<SoundReference> | null) => {
    void editReferences(items => change ? items.map(r => r.id === id ? {...r,...change} : r) :
      items.filter(r => r.id !== id)).catch(fail);
  };
  function render() {
    const t = messages[lang];
    title.textContent = t.title; open.textContent = t.add;
    rows.replaceChildren(...records.map(r => {
      const line = document.createElement('div'), label = document.createElement('label');
      const enabled = document.createElement('input'), gain = document.createElement('select');
      const remove = document.createElement('button');
      line.className = 'reference-row';
      enabled.type = 'checkbox'; enabled.checked = r.enabled;
      enabled.onchange = () => edit(r.id, {enabled:enabled.checked});
      const mode = r.exact ? (lang === 'ko' ? ' · 동일 녹음' : ' · Exact repeat') : '';
      label.append(enabled, ' ' + r.name + mode + ' ');
      gain.setAttribute('aria-label', r.name + ' · ' + t.level);
      const levels = [...new Set([0, 0.15, 0.3, 0.5, 1, r.level])].sort((a,b) => a-b);
      for (const v of levels) gain.add(new Option(v ? Math.round(v*100)+'%' : t.mute, String(v)));
      gain.value = String(r.level);
      gain.onchange = () => edit(r.id,{level:Number(gain.value)});
      remove.type = 'button'; remove.textContent = '×';
      remove.setAttribute('aria-label', r.name + ' · ' + t.remove);
      remove.onclick = () => edit(r.id,null);
      line.append(label, gain, remove); return line;
    }));
  }
  open.onclick = () => { void chrome.tabs.create({url:chrome.runtime.getURL('reference-editor.html#'+lang)}).catch(fail); };
  const onChange = (changes: Record<string,chrome.storage.StorageChange>, area: string) => {
    if (area === 'local' && referenceKey in changes) {
      revision++; records = readReferences(changes[referenceKey].newValue); render();
    }
  };
  chrome.storage.onChanged.addListener(onChange);
  window.addEventListener('pagehide', () => chrome.storage.onChanged.removeListener(onChange),{once:true});
  activeViews.set(container, next => { if (lang !== next) { lang=next; render(); } });
  render();
  const startRevision = revision;
  void chrome.storage.local.get(referenceKey).then(saved => {
    if (revision === startRevision) { records = readReferences(saved[referenceKey]); render(); }
  }).catch(fail);
}
