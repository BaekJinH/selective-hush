import { findSounds, soundCatalog } from './catalog';
import { normalizeSelection, type ExtraSelection } from './selection';

const storageKey = 'fastExtraSounds';
const installed = new WeakSet<HTMLElement>();
const strings = {
  ko: {
    title: '추가로 줄일 소리', help: '선택한 소리가 감지되면 그동안 탭 전체 음량을 줄입니다.',
    search: '소리 이름 검색', example: '예: 포격, 사이렌, artillery', results: '추가할 소리',
    add: '선택 추가', remove: '제거', level: '감지 중 남길 탭 음량',
    none: '선택된 소리 없음', noMatches: '추가할 검색 결과 없음', mute: '음소거',
    error: '소리 설정을 저장하거나 불러오지 못했습니다.',
  },
  en: {
    title: 'Additional sounds to reduce', help: 'The whole tab gets quieter while a selected sound is detected.',
    search: 'Search sound names', example: 'e.g. artillery, siren, 포격', results: 'Sounds to add',
    add: 'Add selection', remove: 'Remove', level: 'Tab volume during detection',
    none: 'No sounds selected', noMatches: 'No matching sounds to add', mute: 'Mute',
    error: 'Could not save or load sound selections.',
  },
};

export function installExtraSoundControls(container: HTMLElement): void {
  if (installed.has(container)) return;
  installed.add(container);
  container.classList.add('extra-sounds');
  const title = document.createElement('h3'), help = document.createElement('p');
  const search = document.createElement('input'), results = document.createElement('select');
  const add = document.createElement('button'), selected = document.createElement('div');
  const levelRow = document.createElement('label'), levelName = document.createElement('span');
  const level = document.createElement('select'), error = document.createElement('p');
  search.type = 'search';
  search.id = 'extra-sound-search';
  results.id = 'extra-sound-result';
  results.multiple = true;
  results.size = 4;
  add.id = 'extra-sound-add';
  add.type = 'button';
  selected.id = 'extra-sound-selected';
  level.id = 'extra-sound-level';
  levelRow.className = 'advancedRow';
  levelRow.append(levelName, level);
  error.setAttribute('role', 'alert');
  error.hidden = true;
  container.append(title, help, selected, search, results, add, levelRow, error);

  let lang: keyof typeof strings = document.documentElement.lang === 'en' ? 'en' : 'ko';
  let selection = normalizeSelection(null);
  let revision = 0;

  function renderMatches() {
    const t = strings[lang];
    const wasChosen = new Set(Array.from(results.selectedOptions, o => Number(o.value)));
    const active = new Set(selection.indices);
    const matches = findSounds(search.value).filter(item => !active.has(item.index));
    const options = matches.map(item => {
      const name = lang === 'ko' ? item.ko + ' · ' + item.en : item.en;
      return new Option(name, String(item.index), false, wasChosen.has(item.index) || matches.length === 1);
    });
    if (!options.length) {
      const empty = new Option(t.noMatches, '');
      empty.disabled = true;
      options.push(empty);
    }
    results.replaceChildren(...options);
    results.disabled = !matches.length;
    add.disabled = !results.selectedOptions.length;
  }

  function render() {
    const t = strings[lang];
    title.textContent = t.title;
    help.textContent = t.help;
    search.placeholder = t.example;
    search.setAttribute('aria-label', t.search);
    results.setAttribute('aria-label', t.results);
    add.textContent = t.add;
    levelName.textContent = t.level;
    level.replaceChildren(...[...new Set([0, .15, .3, .5, selection.level])].sort((a,b) => a-b)
      .map(n => new Option(n === 0 ? t.mute : Math.round(n * 100) + '%', String(n))));
    level.value = String(selection.level);
    const buttons = selection.indices.map(index => {
      const item = soundCatalog[index], button = document.createElement('button');
      button.type = 'button';
      button.dataset.index = String(index);
      button.textContent = item[lang] + ' ×';
      button.title = item.en;
      button.setAttribute('aria-label', item[lang] + ' · ' + t.remove);
      button.onclick = () => edit(current => ({...current, indices: current.indices.filter(i => i !== index)}));
      return button;
    });
    selected.replaceChildren(...buttons);
    if (!buttons.length) selected.textContent = t.none;
    renderMatches();
  }

  async function edit(update: (current: ExtraSelection) => ExtraSelection) {
    try {
      // Serialize edits across popup contexts sharing this extension origin.
      // Merge against current storage so adding one label keeps another tab's edits.
      await navigator.locks.request(storageKey, async () => {
        const saved = await chrome.storage.local.get(storageKey);
        await chrome.storage.local.set({[storageKey]: normalizeSelection(update(normalizeSelection(saved[storageKey])))});
      });
      error.hidden = true;
    } catch {
      error.textContent = strings[lang].error;
      error.hidden = false;
      render();
    }
  }

  search.oninput = renderMatches;
  results.onchange = () => { add.disabled = !results.selectedOptions.length; };
  add.onclick = () => {
    const indices = Array.from(results.selectedOptions, o => Number(o.value));
    if (indices.length) void edit(current => ({...current, indices: [...new Set([...current.indices, ...indices])]}));
  };
  level.onchange = () => {
    const value = Number(level.value);
    void edit(current => ({...current, level: value}));
  };
  const onStorageChange = (changes: Record<string, chrome.storage.StorageChange>, area: string) => {
    if (area !== 'local' || !(storageKey in changes)) return;
    revision++;
    selection = normalizeSelection(changes[storageKey].newValue);
    render();
  };
  chrome.storage.onChanged.addListener(onStorageChange);
  const langObserver = new MutationObserver(() => {
    const next = document.documentElement.lang === 'en' ? 'en' : 'ko';
    if (next !== lang) { lang = next; render(); }
  });
  langObserver.observe(document.documentElement, {attributes: true, attributeFilter: ['lang']});
  window.addEventListener('pagehide', () => {
    chrome.storage.onChanged.removeListener(onStorageChange);
    langObserver.disconnect();
  }, {once: true});
  render();
  const loadingRevision = revision;
  void chrome.storage.local.get(storageKey).then(saved => {
    if (revision !== loadingRevision) return;
    selection = normalizeSelection(saved[storageKey]);
    render();
  }).catch(() => { error.textContent = strings[lang].error; error.hidden = false; });
}
