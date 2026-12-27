import React from 'react';
import { MINE_ICONS, CELL_THEMES, FX_EFFECTS, FLAG_SKINS, getRarity, getFxBackground } from '../../lib/shop';
import { getTileStyle } from '../../lib/skinArt';
import { getLang } from '../../lib/i18n';

const rarityLabels = {
  en: ['Basic','Rare','Legendary','Mythic'],
  ru: ['Обычный','Редкий','Легендарный','Мифический'],
  uk: ['Звичайний','Рідкісний','Легендарний','Міфічний'],
  cs: ['Běžný','Vzácný','Legendární','Mýtický'],
  es: ['Común','Raro','Legendario','Mítico'],
  fr: ['Commun','Rare','Légendaire','Mythique'],
  de: ['Gewöhnlich','Selten','Legendär','Mythisch'],
  zh: ['普通','稀有','传说','神话'],
};
const rarityOrder = ['basic','rare','legendary','mythic'];
export function RarityBadge({ id }) {
  const tier = getRarity(id);
  const text = (rarityLabels[getLang()] || rarityLabels.en)[rarityOrder.indexOf(tier)];
  return <span className={'skin-rarity skin-rarity-' + tier} data-rarity={tier}>{text}</span>;
}

// Icon illustrations use opaque fills, strong silhouettes and only simple reusable SVG shapes.
const ink = '#101827';
export const SkinMine = React.memo(function SkinMine({ id = 'mine_default', size = 14 }) {
  let art;
  switch(id) {
    case 'mine_skull': art = <>
      <path d="M7 16Q3 13 5 8Q7 3 12 3Q19 3 20 9Q22 14 17 17V21H7Z" fill="#dbe4e9" stroke={ink}/><path d="M8 11h3v3H8zm5 0h3v3h-3zm-2 5h2v2h-2zM9 19v3m6-3v3" fill={ink} stroke={ink}/>
    </>; break;
    case 'mine_zap': art = <>
      <path d="M12 2L22 7V17L12 22L2 17V7Z" fill="#244967" stroke="#7edaff"/><path d="M13 3L5 14h6l-1 7 9-12h-6Z" fill="#ffe46e" stroke={ink}/>
    </>; break;
    case 'mine_cat': art = <>
      <path d="M4 20Q1 13 5 10L4 3l7 4h3l6-4-1 8Q23 15 19 20Q12 24 4 20Z" fill="#8155ac" stroke="#d7b8ff"/><path d="M7 13l4 2-4 1zm10 0-4 2 4 1z" fill="#b9ffd4"/><path d="M11 18h2m-5 2 4-1 4 1" stroke="#251735" fill="none"/>
    </>; break;
    case 'mine_ghost': art = <>
      <path d="M3 22V10Q3 2 12 2Q21 2 21 10V22l-5-4-4 4-4-4Z" fill="#a5e6f4" stroke="#ecfeff"/><ellipse cx="9" cy="10" rx="2" ry="3" fill="#25364d"/><ellipse cx="15" cy="10" rx="2" ry="3" fill="#25364d"/><ellipse cx="12" cy="16" rx="1.5" ry="2" fill="#47658a"/>
    </>; break;
    case 'mine_flame': art = <>
      <path d="M12 1Q18 7 17 11l4-3q4 13-9 15Q1 21 3 13l4 2Q6 7 12 1Z" fill="#f06442" stroke="#ffb45c"/><path d="M12 9q0 4 4 6 3 7-4 7t-4-7z" fill="#ffdd7c"/><path d="M12 16q4 6 0 7-4-1 0-7" fill="#fff3cd"/>
    </>; break;
    case 'mine_radiation': art = <>
      <circle cx="12" cy="12" r="10" fill="#e1cf4f" stroke="#fbf8b8"/><circle cx="12" cy="12" r="2" fill={ink}/>{[0,120,240].map(a=><path key={a} transform={'rotate('+a+' 12 12)'} d="M9 9 6 3Q12 1 17 4l-3 5Q12 7 9 9Z" fill={ink}/>)}
    </>; break;
    case 'mine_biohazard': art = <>
      <path d="M12 1 22 7v10l-10 6-10-6V7Z" fill="#264d43" stroke="#8cf0a7"/>{[0,120,240].map(a=><g key={a} transform={'rotate('+a+' 12 12)'}><circle cx="12" cy="7" r="4.3" fill="none" stroke="#9dff83" strokeWidth="2"/><path d="M12 8v4" stroke="#9dff83" strokeWidth="2"/></g>)}<circle cx="12" cy="12" r="2.1" fill="#e1ffd9"/>
    </>; break;
    case 'mine_crown': art = <>
      <path d="M3 7 8 12 12 2 16 12 21 7 19 20H5Z" fill="#e1a546" stroke="#fff0ae" strokeWidth="1.2"/><path d="M6 17h12v3H6Z" fill="#fff0ae"/><path d="M12 10l3 4-3 4-3-4Z" fill="#a34fcd" stroke="#fae9ff"/><circle cx="3" cy="7" r="1.7" fill="#fff3b0"/><circle cx="21" cy="7" r="1.7" fill="#fff3b0"/><circle cx="12" cy="2" r="1.7" fill="#fff3b0"/>
    </>; break;
    case 'mine_gem': art = <>
      <path d="M5 3h14l4 7-11 13L1 10Z" fill="#841cd1" stroke="#ecd5ff"/><path d="M5 3 8 10H1zm14 0-3 7h7zM8 10 12 3l4 7z" fill="#b8cbff"/><path d="M8 10h8l-4 13Z" fill="#6fe8ec"/><path d="M1 10h22" stroke="#f4cbff"/>
    </>; break;
    default: art = <>
      <circle cx="11" cy="14" r="8" fill="#546275" stroke="#cbd5e1"/><path d="M8 6V3h6v4" fill="#79879b" stroke="#bfcbd8"/><path d="M13 3q3-3 6 1" fill="none" stroke="#dfae54" strokeWidth="1.8"/><path d="M20 1v5m-2-2h4" stroke="#ffd277"/><path d="M6 13q0-4 4-5" fill="none" stroke="#d8e6f0" strokeWidth="1.7"/>
    </>;
  }
  return <svg aria-hidden="true" className="skin-icon" width={size} height={size} viewBox="0 0 24 24" strokeLinejoin="round" strokeWidth="1.2" fill="none">{art}</svg>;
});

const flagArt = {
  flag_default: ['#e7bb55','#714a1e','M5 4h12v10H5Z','M7 6h8v2H7Z'],
  flag_gold: ['#ffcc54','#956024','M5 3h16l-5 6 5 6H5Z','M7 5h8l-2 3H7Z'],
  flag_cyan: ['#43dbe5','#125c76','M5 3h17l-5 5 3 5H5Z','M7 5h9v2H7Zm0 4h6v2H7Z'],
  flag_coral: ['#fa8195','#97264c','M5 3h13l-2 6 2 6H5Z','M8 7q3-4 6 0l-3 4Z'],
  flag_ice: ['#a7eaff','#4c8ed1','M5 3h15l-3 5 3 5H5Z','M11 4v8m-4-4h8m-7-3 6 6m0-6-6 6'],
  flag_lime: ['#9fdf77','#36794b','M5 3h16l-5 6 5 6H5Z','M8 11q0-7 8-7-1 7-8 7Z'],
  flag_violet: ['#c5a5f8','#624baf','M5 3h16l-6 6 6 6H5Z','M11 4l4 5-4 5-4-5Z'],
  flag_silver: ['#d3dce6','#596e86','M5 3h16v13l-8-4-8 4Z','M8 6l5 4 5-4v3l-5 4-5-4Z'],
  flag_mono: ['#e0e6ea','#334155','M5 3h16v12l-8-3-8 3Z','M6 5h5v4H6Zm5 4h5v4h-5Zm5-4h4v4h-4Z'],
};
export const SkinFlag = React.memo(function SkinFlag({ id, color, size=14 }) {
  const uid=React.useId().replace(/[^a-zA-Z0-9_-]/g,'');
  const flagId=id || (color === 'rainbow' ? 'flag_rainbow' : Object.keys(FLAG_SKINS).find(k=>FLAG_SKINS[k].color===color) || 'flag_default');
  const rainbow=flagId==='flag_rainbow';
  const [main, shade, banner, emblem]=flagArt[flagId] || flagArt.flag_gold;
  return <svg aria-hidden="true" className="skin-icon" width={size} height={size} viewBox="0 0 24 24" strokeLinejoin="round">
    {rainbow&&<defs><linearGradient id={uid} x1="0" x2="1" y1="0" y2="1"><stop stopColor="#92eaff"/><stop offset=".25" stopColor="#83f4a5"/><stop offset=".5" stopColor="#ffe17f"/><stop offset=".75" stopColor="#f798c9"/><stop offset="1" stopColor="#b29bff"/></linearGradient></defs>}
    <path d="M4 22V2" stroke="#cfdae8" strokeWidth="2.4" strokeLinecap="round"/>
    <path d={rainbow?'M5 3h17l-6 6 6 6H5Z':banner} fill={rainbow?'url(#'+uid+')':main} stroke={rainbow?'#fff':shade} strokeWidth="1"/>
    {!rainbow&&<path d={emblem} fill={flagId==='flag_ice'?'none':shade} stroke={flagId==='flag_ice'?shade:'none'} strokeWidth="1" strokeLinecap="round"/>}
  </svg>;
});

// Authored signatures for each explosion: volumetric layers, rings and finite rays.
// The preview and actual in-game flash use identical SVG geometry.
const fxArt = {
  fx_default: ['#ff6587','#ffe0d3','burst',6],
  fx_gold: ['#ffca4f','#fff2ab','star',8],
  fx_silver: ['#b2d8e5','#f5fbff','shards',8],
  fx_rainbow: ['#b990ff','#ffd6f6','rainbow',7],
  fx_shockwave: ['#55d8ff','#d9ffff','ring',6],
  fx_void: ['#8c69dc','#d7c3ff','void',6],
  fx_lime: ['#76eaa0','#d3ffb6','petals',6],
  fx_ultraviolet: ['#c083ff','#f4e3ff','bolt',8],
  fx_ember: ['#f5824c','#ffe2a0','embers',10],
  fx_aurora: ['#7df1bd','#c7d0ff','aurora',8],
  fx_gold_premium: ['#ffc85c','#fff0b0','liquid',10],
  fx_ice_premium: ['#7dddff','#ecfdff','ice',6],
  fx_fire_premium: ['#ff8745','#fff5a8','fire',8],
  fx_rainbow_premium: ['#bca2ff','#ffffff','nova',12],
};
const prism=['#8de6ff','#92f7ad','#ffe18e','#ff9aa1','#c4a4ff','#89c2ff'];
function EffectArt({ id='fx_default' }) {
  const [color,light,shape,n]=fxArt[id] || fxArt.fx_default;
  const rays=Array.from({ length:n },(_,i)=>i);
  const rainbow=shape==='rainbow'||shape==='nova';
  return <svg aria-hidden="true" viewBox="0 0 100 100" className="skin-effect-art" strokeLinejoin="round">
    <circle cx="50" cy="50" r="42" stroke={color} fill="none" opacity=".22" strokeWidth="2"/>
    {shape==='void'? <><circle cx="50" cy="50" r="27" fill="#111124" stroke={color} strokeWidth="4"/><path d="M15 50Q50 12 82 47Q55 85 23 62" fill="none" stroke={light} strokeWidth="3" opacity=".9"/></>:
    shape==='ring'? <><circle cx="50" cy="50" r="36" fill="none" stroke={color} strokeWidth="6"/><circle cx="50" cy="50" r="25" fill="none" stroke={light} strokeWidth="2.5"/><circle cx="50" cy="50" r="13" fill={color} opacity=".35"/></>:
    shape==='aurora'? <><path d="M5 57Q25 23 48 45T95 36L87 61Q65 81 43 57T8 73Z" fill="#49b4e1"/><path d="M5 44Q25 13 48 36T95 25L91 47Q65 67 44 43T10 65Z" fill={color}/><path d="M10 46Q39 24 53 46T91 32" stroke="#dcf7ff" strokeWidth="3" fill="none"/></>:
    <><circle cx="50" cy="50" r={shape==='nova'?26:19} fill={color} opacity=".7"/><path d="M50 20 58 40 77 33 65 50 77 67 58 61 50 81 42 61 23 67 35 50 23 33 42 40Z" fill={light} opacity=".92"/></>}
    {rays.map(i=>{
      const c=rainbow?prism[i%prism.length]:color;
      const transform='rotate('+(i*360/n)+' 50 50)';
      if(shape==='ice')return <g key={i} transform={transform} stroke={light} fill={color}><path d="M50 6 57 21 50 39 43 21Z"/><path d="M50 21 43 14M50 21 57 14" strokeWidth="2"/></g>;
      if(shape==='fire'||shape==='embers')return <g key={i} transform={transform}><path d="M46 39Q33 20 50 7Q48 20 59 22Q62 32 46 39Z" fill={c}/><path d="M49 32 52 17 55 29Z" fill={light}/></g>;
      if(shape==='bolt')return <path key={i} transform={transform} d="M46 38 59 15 51 18 57 4 40 26 48 24Z" fill={c} stroke={light} strokeWidth=".7"/>;
      if(shape==='petals'||shape==='liquid')return <g key={i} transform={transform}><path d="M50 7Q66 24 50 40Q34 24 50 7Z" fill={c}/><circle cx="50" cy="19" r="2.5" fill={light}/></g>;
      if(shape==='shards'||shape==='nova')return <path key={i} transform={transform} d="M50 5 57 27 50 36 43 27Z" fill={c} stroke={light} strokeWidth="1"/>;
      if(shape==='void'||shape==='ring'||shape==='aurora')return <circle key={i} transform={transform} cx="50" cy="8" r="2.5" fill={light}/>;
      return <path key={i} transform={transform} d="M50 5 55 28 50 39 45 28Z" fill={c}/>;
    })}
    {shape==='nova'&&<path d="M50 9 57 42 91 50 57 58 50 91 43 58 9 50 43 42Z" fill="#fff" opacity=".72"/>}
  </svg>;
}
export function SkinPreview({ id }) {
  const mine=MINE_ICONS[id],theme=CELL_THEMES[id],fx=FX_EFFECTS[id],flag=FLAG_SKINS[id];
  return <div className={'skin-preview skin-preview-'+getRarity(id)} data-skin={id}>
    {mine&&<SkinMine id={id} size={44}/>}
    {flag&&<SkinFlag id={id} size={44}/>}
    {theme&&<div className="skin-preview-grid" style={getTileStyle(theme)}>
      {[null,null,1,null,2,3,null,4,5].map((n,i)=><div key={i} className={'skin-preview-cell '+(n?'skin-tile-open':'skin-tile-hidden')} style={n?{color:theme.number[n]}:undefined}>{n}</div>)}
    </div>}
    {fx&&<EffectArt id={id}/>}
  </div>;
}
export function ExplosionFlash({ effect, point }) {
  if(!point)return null;
  return <div key={point.id || (point.x+':'+point.y)} className="explosion-flash" style={{left:point.x,top:point.y,'--fx-background':getFxBackground(effect?.color)}} data-testid="fx-flash" aria-hidden="true">
    <EffectArt id={effect?.id}/>
  </div>;
}
