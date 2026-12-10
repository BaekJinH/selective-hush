import { MAX_REFERENCES } from '../../../../packages/engine/src/reference-mask';
import { extractReference } from './extract';
import { editReferences } from './store';
import { encodeExactSound } from './exact';

const strings = {
  ko:{title:'내 예시 소리 등록', help:'원하는 소리만 담긴 12초 이하의 WAV를 고르세요. 이 기기에 주파수 분포를 저장해 비슷한 소리 성분을 줄입니다. 대사나 음악이 함께 든 예시는 그 소리까지 줄일 수 있습니다.',
    name:'팝업에서 사용할 이름', file:'예시 소리 파일', save:'등록', busy:'소리 분석 중…', done:'등록했습니다. 재생 중인 탭의 팝업에서 남길 음량을 바꿀 수 있습니다.',
    length:'12초 이하, 12 MB 이하의 모노 또는 스테레오 WAV를 선택하세요.', limit:'예시는 최대 8개입니다. 팝업에서 사용하지 않는 예시를 삭제하세요.',
    silent:'파일에서 소리를 찾을 수 없습니다.', failed:'파일을 읽거나 예시를 저장하지 못했습니다.'},
  en:{title:'Add a sound example', help:'Choose a WAV up to 12 seconds containing the sound on its own. A frequency profile stays on this device and is used to reduce similar sound components. Speech or music present in the example may also be attenuated.',
    name:'Name to display in the popup', file:'Sound example file', save:'Add example', busy:'Analyzing audio…', done:'Saved. Set the level in the popup on the playing tab.',
    length:'Choose a mono or stereo WAV up to 12 seconds and 12 MB.', limit:'You can keep eight examples. Remove an unused example in the popup.',
    silent:'No sound found in this file.', failed:'Could not read the file or save this example.'},
};
const lang = location.hash === '#en' ? 'en':'ko';
const t = strings[lang];
const exactText = lang==='ko'
  ? {label:'동일 녹음 반복 제거 · 1.2초 이하 모노 WAV의 파형을 이 기기에 저장합니다.',error:'동일 녹음에는 1.2초 이하의 짧은 모노 효과음 WAV를 선택하세요.'}
  : {label:'Match exact repeats · Store the waveform of a mono WAV up to 1.2 seconds on this device.',error:'For exact repeats, choose a short mono effect WAV up to 1.2 seconds.'};
document.getElementById('exact-label')!.textContent = exactText.label;
document.documentElement.lang = lang;
document.title = t.title + ' · Selective Hush';
for (const [id,value] of Object.entries({title:t.title, help:t.help, 'name-label':t.name, 'file-label':t.file, 'ref-submit':t.save})) {
  document.getElementById(id)!.textContent = value;
}
const form = document.querySelector('form')!;
const exactInput = document.querySelector<HTMLInputElement>('#ref-exact')!;
const help = document.getElementById('help')!;
exactInput.onchange = () => {
  help.textContent = !exactInput.checked ? t.help : lang === 'ko'
    ? '효과음 하나가 단독으로 담긴 파일을 고르세요. 같은 녹음이 다시 들릴 때 저장한 파형을 맞춰 줄입니다. 팝업에서 예시를 삭제하면 저장한 파형도 지워집니다.'
    : 'Choose one effect on its own. Matching uses the saved waveform when that same recording plays again. Removing the example in the popup also removes the saved waveform.';
};
const fileInput = document.querySelector<HTMLInputElement>('#ref-file')!;
const nameInput = document.querySelector<HTMLInputElement>('#ref-name')!;
const submit = document.querySelector<HTMLButtonElement>('#ref-submit')!;
const status = document.getElementById('status')!;
let saving = false;
form.onsubmit = async event => {
  event.preventDefault();
  if (saving) return;
  const file = fileInput.files?.[0], name = nameInput.value.trim().slice(0,64);
  if (!file || !name) return;
  saving = true; submit.disabled = true; status.textContent = t.busy;
  try {
    if (file.size > 12_000_000 || file.size < 44) throw Error('length');
    const bytes = await file.arrayBuffer();
    const magic = new DataView(bytes);
    if (magic.getUint32(0) !== 0x52494646 || magic.getUint32(8) !== 0x57415645) throw Error('length');
    const ctx = new OfflineAudioContext(1,1,48000);
    const decoded = await ctx.decodeAudioData(bytes);
    if (decoded.numberOfChannels > 2 || decoded.duration > 12) throw Error('length');
    const spectra = extractReference(decoded.getChannelData(0),decoded.getChannelData(decoded.numberOfChannels-1));
    const exactMode = exactInput.checked;
    if (exactMode && decoded.numberOfChannels !== 1) throw Error('exactLength');
    const exact = exactMode ? encodeExactSound(decoded.getChannelData(0)) : undefined;
    const fresh = {id:crypto.randomUUID(),name,enabled:true,level:0.15,spectra,...(exact ? {exact} : {})};
    await editReferences(items => {
      if (items.length >= MAX_REFERENCES) throw Error('limit');
      return [...items,fresh];
    });
    form.reset(); help.textContent = t.help; status.textContent = t.done;
  } catch (err) {
    const code = err instanceof Error ? err.message : '';
    if(code==='exactIndistinct') {
      status.textContent=lang==='ko'?'이 소리는 반복 위치를 구분하기 어렵습니다. 동일 녹음 옵션을 끄고 주파수 예시로 등록하세요.':
        'This example has no distinctive repeat signature. Turn off exact matching to register a frequency profile.';
    } else status.textContent = code === 'exactLength' ? exactText.error : code === 'length' ? t.length : code === 'limit' ? t.limit : code === 'silent' ? t.silent : t.failed;
  } finally { saving = false; submit.disabled = false; }
};
