import { CELL_THEMES, getAccent, getSkinGradient } from './shop';

// Texture and material, not simply border color. Reusable CSS backgrounds, no SVG per cell.
const tiles = {
  cell_default: ['linear-gradient(145deg,#28333f,#161f29)', '#101922', '#426478', 3],
  cell_gold: ['linear-gradient(145deg,#554321,#302915 60%,#413016)', '#261f12', '#b48b37', 3],
  cell_coral: ['linear-gradient(145deg,#502b37,#2a1825)', '#291720', '#aa5066', 8],
  cell_ice: ['linear-gradient(140deg,#294b60,#1d3047 70%,#2c4157)', '#152b3c', '#75bcd6', 4],
  cell_retro: ['repeating-linear-gradient(0deg,#1d3924 0 2px,#24492b 2px 3px)', '#102519', '#579e51', 1],
  cell_silver: ['repeating-linear-gradient(105deg,#626d79 0 1px,#475460 1px 3px,#37424e 3px 4px)', '#28323e', '#b6c4d2', 4],
  cell_plasma: ['radial-gradient(ellipse at 18% 15%,#4c369e 0%,transparent 55%),linear-gradient(145deg,#15495a,#151d49)', '#101c39', '#5bcce4', 7],
  cell_aurora: ['radial-gradient(ellipse at 15% 30%,#13785b,transparent 55%),radial-gradient(ellipse at 90% 85%,#542591,transparent 60%),#102c35', '#142c2d', '#70dcb0', 6],
  cell_sunset: ['linear-gradient(170deg,#7a4b3b,#67424d 35%,#303156 36%,#322b40 64%,#1c243d 65%)', '#39283d', '#eb9265', 5],
  cell_violet: ['linear-gradient(60deg,transparent 44%,#5f4b934d 45% 52%,transparent 53%),linear-gradient(145deg,#513c70,#251a3d)', '#211735', '#be93ed', 6],
  cell_mono: ['repeating-linear-gradient(135deg,#313946 0 3px,#252b34 3px 6px)', '#1d222a', '#909daa', 0],
  cell_gold_premium: ['linear-gradient(115deg,#957327 0%,#6f4f1c 27%,#c68f3c 28%,#604018 33%,#3f2a13 68%,#9f7836)', '#322512', 'linear-gradient(135deg,#fff1ad,#b77922,#ffdc7f)', 4],
  cell_ice_premium: ['linear-gradient(35deg,transparent 48%,#84cee4 49% 53%,transparent 54%),linear-gradient(145deg,#407ba3,#173e62 55%,#5eabc0)', '#17344b', 'linear-gradient(135deg,#efffff,#4098c7,#a8ebfa)', 7],
  cell_fire_premium: ['linear-gradient(40deg,transparent 45%,#f1a148 46% 52%,transparent 53%),linear-gradient(140deg,#712e23,#2c1724 50%,#9b4827)', '#361a1b', 'linear-gradient(135deg,#ffe4a1,#f99c36,#c4543b)', 5],
  cell_rainbow_premium: ['conic-gradient(from 220deg,#62376f,#204e78,#1e716a,#865f36,#8c3d6c,#62376f)', '#222b3c', 'linear-gradient(135deg,#8de8ff,#adffc5,#ffe092,#ff9ad5,#c5adff)', 6],
};
export const getTileStyle = (theme = CELL_THEMES.cell_default) => {
  const [surface, open, border, radius] = tiles[theme?.id] || tiles.cell_default;
  const edge = border.startsWith('linear-gradient') ? border : 'linear-gradient(' + border + ',' + border + ')';
  return {
    '--skin-accent': getAccent(theme.accent),
    '--skin-surface': surface.startsWith('linear-gradient') || surface.startsWith('radial-gradient') || surface.startsWith('repeating-linear-gradient') || surface.startsWith('conic-gradient') ? surface : 'linear-gradient(' + surface + ',' + surface + ')',
    '--skin-open': open,
    '--skin-edge': edge,
    '--skin-radius': radius + 'px',
    '--skin-gradient': getSkinGradient(theme.accent) || getAccent(theme.accent),
  };
};
