import { describe, expect, it } from 'vitest';
import { findSounds, soundCatalog } from '../src/extra-sounds/catalog';
import english from '../src/extra-sounds/labels.json';
import korean from '../src/extra-sounds/labels-ko.json';

describe('selectable model labels', () => {
  it('maps every classifier index to a searchable Korean and English label', () => {
    expect(english).toHaveLength(521);
    expect(korean).toHaveLength(english.length);
    expect(findSounds('')).toHaveLength(english.length);
    for (const {index, en, ko} of soundCatalog) {
      expect(ko).toMatch(/[가-힣]/);
      expect(findSounds(en).some(item => item.index === index)).toBe(true);
      expect(findSounds(ko).some(item => item.index === index)).toBe(true);
    }
  });

  it.each([
    ['포격 소리', 'Artillery fire'], ['SHELLING', 'Artillery fire'],
    ['연사 소리', 'Machine gun'], ['automatic-fire', 'Machine gun'],
    ['gunshots', 'Gunshot, gunfire'], ['강아지 짖음', 'Bark'],
    ['공습 사이렌', 'Civil defense siren'], ['불꽃축제', 'Fireworks'],
    ['비명 지르는 소리', 'Screaming'], ['현장 녹음', 'Field recording'],
  ])('finds %s under the expected model index', (query, name) => {
    expect(findSounds(query).some(item => item.en === name)).toBe(true);
  });
});
