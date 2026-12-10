import english from './labels.json';
import korean from './labels-ko.json';

const aliases: Record<number, string> = {
  11: '비명소리 고함소리 악 비명 지르는 소리',
  20: '아기울음소리 애기우는소리',
  70: '개소리 강아지 짖음 짖는소리 멍멍',
  302: '빵빵 클락션 경적음',
  391: '공습 사이렌 경보음 siren air raid',
  420: '폭음 폭발소리 폭파소리 explosion blast',
  421: '총 소리 총쏘는소리 총쏘기 발사음 총격 gunshots shooting',
  422: '연발총 기관총소리 연사 소리 machinegun automatic fire',
  423: '연속 총성 일제사격 총격전',
  424: '대포소리 대포발사 포성 포탄소리 포격소리 포사격 cannon shelling',
  426: '폭죽놀이 불꽃축제',
  437: '유리깨지는소리 유리파편 깨지는소리',
};

function searchKey(value: string): string {
  return value.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
}

export const soundCatalog = english.map((en, index) => ({
  index,
  en,
  ko: korean[index],
  keys: [korean[index], en, aliases[index] ?? ''].map(searchKey),
}));

export function findSounds(query: string) {
  const key = searchKey(query);
  return soundCatalog.filter(item => item.keys.some(value => value.includes(key)));
}
