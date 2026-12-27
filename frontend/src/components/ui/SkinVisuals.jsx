import React from 'react';
import { Flag } from 'lucide-react';
import { MINE_ICONS, CELL_THEMES, FX_EFFECTS, FLAG_SKINS, getAccent, getSkinGradient, getFxBackground } from '../../lib/shop';

// Static SVG gradients are cheap even with hundreds of cells on screen.
export const SkinFlag = React.memo(function SkinFlag({ color = '#FFD700', size = 14 }) {
  const id = React.useId().replace(/[^a-zA-Z0-9_-]/g, '');
  if (color !== 'rainbow') return <Flag size={size} strokeWidth={2.5} style={{ color }} />;
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.5">
      <defs><linearGradient id={id} x1="0" y1="0" x2="17" y2="15" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#00E5FF" /><stop offset="30%" stopColor="#00FF9D" />
        <stop offset="55%" stopColor="#FFD700" /><stop offset="78%" stopColor="#FF2A6D" /><stop offset="100%" stopColor="#A855F7" />
      </linearGradient></defs>
      <path d="M4 22V4" stroke={'url(#' + id + ')'} />
      <path d="M4 4H14l-1.5 4L14 12H4" stroke={'url(#' + id + ')'} />
    </svg>
  );
});
export function SkinPreview({ id }) {
  const mine = MINE_ICONS[id];
  const theme = CELL_THEMES[id];
  const fx = FX_EFFECTS[id];
  const flag = FLAG_SKINS[id];
  const Icon = mine?.icon;
  return <div className="skin-preview">
    {Icon && <Icon size={28} strokeWidth={2} className="neon-cyan" />}
    {flag && <SkinFlag color={flag.color} size={28} />}
    {theme && <div className="grid grid-cols-3 gap-1">{[1,2,3,4,5,6].map(n => (
      <div key={n} className="skin-preview-cell" style={{
        '--skin-accent': getAccent(theme.accent),
        '--skin-gradient': getSkinGradient(theme.accent) || getAccent(theme.accent),
        color: theme.number[n],
      }}>{n}</div>
    ))}</div>}
    {fx && <div className="skin-preview-fx" style={{ background: getFxBackground(fx.color) }} />}
  </div>;
}
export function ExplosionFlash({ effect, point }) {
  if (!point) return null;
  return <div key={point.id || (point.x + ':' + point.y)} className="explosion-flash"
    style={{ left: point.x, top: point.y, background: getFxBackground(effect?.color) }}
    data-testid="fx-flash" aria-hidden="true" />;
}
