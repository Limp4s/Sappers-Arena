import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MINE_ICONS, CELL_THEMES, FX_EFFECTS, FLAG_SKINS, DEFAULT_EQUIPPED, getAccent, getSkinGradient, getFxBackground, getRarity, normalizeEquipped, loadEquipped, saveEquipped } from './shop';
import { SkinPreview, SkinFlag, SkinMine, RarityBadge, ExplosionFlash } from '../components/ui/SkinVisuals';
import { getTileStyle } from './skinArt';
import { Cell } from '../components/game/GameParts';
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

test('rarity is stable and all 49 catalogue definitions have art identifiers', () => {
  const ids = Object.keys({...MINE_ICONS,...CELL_THEMES,...FX_EFFECTS,...FLAG_SKINS});
  expect(new Set(ids.map(getRarity))).toEqual(new Set(['basic','rare','legendary','mythic']));
  expect(getRarity('mine_default')).toBe('basic');
  expect(getRarity('mine_flame')).toBe('rare');
  expect(getRarity('cell_aurora')).toBe('legendary');
  expect(getRarity('fx_rainbow_premium')).toBe('mythic');
  for(const [id, def] of Object.entries({...MINE_ICONS,...CELL_THEMES,...FX_EFFECTS,...FLAG_SKINS})) expect(def.id).toBe(id);
});
test('each tile material and illustrated mine and flag is unique', () => {
  const materials=Object.values(CELL_THEMES).map(theme => getTileStyle(theme)['--skin-surface']);
  expect(new Set(materials).size).toBe(15);
  for(const [catalog,Graphic] of [[MINE_ICONS,SkinMine],[FLAG_SKINS,SkinFlag]]) {
    const visuals=Object.keys(catalog).map(id=>renderToStaticMarkup(<Graphic id={id}/>));
    expect(new Set(visuals).size).toBe(10);
  }
});
test('new gameplay cosmetics do not reveal hidden mine presence and match preview material', () => {
  const theme=CELL_THEMES.cell_rainbow_premium;
  const props={r:0,c:0,mineSkin:'mine_gem',flagSkin:'flag_ice',cellTheme:theme};
  const safe=renderToStaticMarkup(<Cell {...props} cell={{revealed:false,mine:false,flagged:false,adjacent:0}}/>);
  const mine=renderToStaticMarkup(<Cell {...props} cell={{revealed:false,mine:true,flagged:false,adjacent:0}}/>);
  expect(safe).toBe(mine);
  expect(safe).toContain(getTileStyle(theme)['--skin-surface']);
  expect(renderToStaticMarkup(<Cell {...props} cell={{revealed:true,mine:true}}/>)).toContain('fill="#841cd1"');
  expect(renderToStaticMarkup(<Cell {...props} cell={{revealed:false,flagged:true}}/>)).toContain('fill="#a7eaff"');
});
test('photosheet renders all current component artwork for browser smoke tests', () => {
  if(!process.env.SKIN_ART_SHEET) return;
  const fs=require('fs');
  const css = fs.readFileSync('src/index.css','utf8').replace(/@import url\([^;]+;/g,'').replace(/@tailwind [^;]+;/g,'');
  const catalog={...MINE_ICONS,...CELL_THEMES,...FX_EFFECTS,...FLAG_SKINS};
  const tiles=Object.entries(catalog).map(([id,def])=><article key={id}><SkinPreview id={id}/><div className="caption">{def.name}<RarityBadge id={id}/></div></article>);
  const testBoard=Array.from({length:900},(_,i)=><Cell key={i} r={Math.floor(i/30)} c={i%30} cell={{revealed:false,mine:i%7===0,flagged:i%13===0}} cellTheme={CELL_THEMES.cell_rainbow_premium} flagSkin="flag_rainbow" flagColor="rainbow"/>);
  const body=renderToStaticMarkup(<><h1>Cosmetic collection / 49 skins</h1><section className="sheet">{tiles}</section><h2>Gameplay stress board / 900 cells</h2><section className="test-board">{testBoard}</section><pre id="browser-result"/></>);
  fs.writeFileSync(process.env.SKIN_ART_SHEET, '<!doctype html><meta charset="utf-8"><style>'+css+'.sheet{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:10px;padding:12px} article{padding:8px;background:#18202a;border:1px solid #364555;border-radius:12px}.caption{font-size:11px;display:flex;justify-content:space-between;margin-top:8px;gap:4px}body{padding:12px;color:#eaf1fa}h1{font-size:22px}.test-board{display:grid;grid-template-columns:repeat(30,18px);gap:2px}.test-board .cell{width:18px;height:18px}</style>'+body+'<script>setTimeout(()=>{document.querySelector("#browser-result").textContent=JSON.stringify({previews:document.querySelectorAll(".skin-preview").length,tiles:document.querySelectorAll(".test-board .cell").length,animations:document.getAnimations().length,patterns:Array.from(document.querySelectorAll(".skin-tile-hidden")).filter(el=>getComputedStyle(el).backgroundImage!=="none").length,boardBackground:getComputedStyle(document.querySelector(".test-board .cell-hidden")).backgroundImage})},100)</script>');
});
