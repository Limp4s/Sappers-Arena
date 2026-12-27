import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MINE_ICONS, CELL_THEMES, FX_EFFECTS, FLAG_SKINS, DEFAULT_EQUIPPED, getAccent, getSkinGradient, getFxBackground, normalizeEquipped, loadEquipped, saveEquipped } from './shop';
import { SkinPreview, SkinFlag, ExplosionFlash } from '../components/ui/SkinVisuals';
jest.mock('./player', () => ({ getStoredNickname: () => 'tester' }));

beforeEach(() => localStorage.clear());

test('every catalogue id has a renderable, static preview', () => {
  const catalog = { ...MINE_ICONS, ...CELL_THEMES, ...FX_EFFECTS, ...FLAG_SKINS };
  expect(Object.keys(catalog)).toHaveLength(49);
  for (const id of Object.keys(catalog)) {
    const html = renderToStaticMarkup(<SkinPreview id={id} />);
    expect(html).toMatch(/skin-preview/);
    expect(html).not.toContain('animateTransform');
    expect(html).not.toContain('drop-shadow');
    expect(html).not.toBe('<div class="skin-preview"></div>');
  }
});
test('all themes have valid number and accent colors, premium themes have gradients', () => {
  for (const def of Object.values(CELL_THEMES)) {
    expect(getAccent(def.accent)).toMatch(/^#[0-9a-f]{6}$/i);
    for (let n = 1; n <= 8; n++) expect(def.number[n]).toMatch(/^#[0-9a-f]{6}$/i);
    if (!def.accent.startsWith('#')) expect(getSkinGradient(def.accent)).toMatch(/^linear-gradient/);
  }
});
test('all explosion effects render valid distinct gradient visuals', () => {
  const backgrounds = Object.values(FX_EFFECTS).map(def => getFxBackground(def.color));
  expect(new Set(backgrounds).size).toBe(backgrounds.length);
  for (const effect of Object.values(FX_EFFECTS)) {
    const html = renderToStaticMarkup(<ExplosionFlash effect={effect} point={{x: 40, y: 30, id: 1}} />);
    expect(html).toMatch(/gradient\(/);
    expect(html).toContain('left:40px');
  }
  expect(renderToStaticMarkup(<ExplosionFlash />)).toBe('');
});
test('rainbow flags use unique static gradients and only necessary paths', () => {
  const html = renderToStaticMarkup(<><SkinFlag color="rainbow" /><SkinFlag color="rainbow" /></>);
  expect((html.match(/<path/g) || []).length).toBe(4);
  const ids = [...html.matchAll(/<linearGradient id="([^"]+)"/g)].map(match => match[1]);
  expect(new Set(ids).size).toBe(2);
  expect(html).not.toContain('animateTransform');
  expect(html).not.toContain('drop-shadow');
});
test('invalid equipment falls back to default and accounts stay isolated', () => {
  const chosen = { mine:'mine_cat', cell:'cell_rainbow_premium', fx:'fx_void', flag:'flag_rainbow' };
  expect(normalizeEquipped(chosen)).toEqual(chosen);
  expect(normalizeEquipped({ mine: 'cell_gold', fx: 'nonsense', flag: '__proto__' })).toEqual(DEFAULT_EQUIPPED);
  expect(normalizeEquipped(chosen, ['mine_cat'])).toEqual({...DEFAULT_EQUIPPED, mine:'mine_cat'});
  saveEquipped(chosen, 'alice');
  expect(loadEquipped('alice')).toEqual(chosen);
  expect(loadEquipped('bob')).toEqual(DEFAULT_EQUIPPED);
  saveEquipped(chosen, '');
  expect(loadEquipped('bob')).toEqual(DEFAULT_EQUIPPED);
});
