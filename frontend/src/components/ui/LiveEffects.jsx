import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useLang } from '../../lib/i18n';
import { effectText } from '../../lib/liveEffectsText';
import { effectsEnabled, setEffectsEnabled, PREF_EVENT, newEffectsClientId, pollLiveEffect, validEffect } from '../../lib/liveEffects';
import './liveEffects.css';

function useEffectsPreference() {
  const [enabled, setEnabled] = useState(effectsEnabled);
  useEffect(() => {
    const changed = e => setEnabled(typeof e?.detail === 'boolean' ? e.detail : effectsEnabled());
    window.addEventListener(PREF_EVENT, changed);
    window.addEventListener('storage', changed);
    return () => {
      window.removeEventListener(PREF_EVENT, changed);
      window.removeEventListener('storage', changed);
    };
  }, []);
  return enabled;
}

export function LiveEffectsPreference() {
  const [lang] = useLang();
  const enabled = useEffectsPreference();
  return (
    <label className="glass-panel-light rounded-xl p-4 flex gap-3 items-center cursor-pointer">
      <div className="flex-1">
        <div className="font-display text-sm">{effectText(lang,'preference')}</div>
        <div className="text-xs text-slate-400 mt-1">{effectText(lang,'prefHint')}</div>
      </div>
      <input type="checkbox" checked={enabled} onChange={e => setEffectsEnabled(e.target.checked)}
        aria-label={effectText(lang,'preference')} data-testid="live-effects-preference" />
    </label>
  );
}

const COLORS = ['#ffcc42', '#67d9ff', '#fc638b', '#a8ff7c', '#b69bff', '#ffed91'];
function ParticleRain({ kind }) {
  const amount = kind === 'white' ? 0 : kind === 'snow' ? 26 : 32;
  return Array.from({ length: amount }, (_, i) => {
    const glyph = kind === 'snow' ? ['❄','✦','·'][i % 3] : kind === 'hearts' ? '♥' : null;
    const style = {
      '--fx-left': ((i * 37 + 5) % 100) + '%',
      '--fx-delay': -((i * 71) % 3000) + 'ms',
      '--fx-speed': (2700 + (i * 297) % 2200) + 'ms',
      '--fx-drift': (i % 2 ? 1 : -1) * (15 + i % 36) + 'px',
      '--fx-color': COLORS[i % COLORS.length],
      '--fx-size': (12 + (i * 7) % 19) + 'px',
    };
    return <span aria-hidden="true" className={'arena-effect-particle arena-effect-particle--'+kind} key={i} style={style}>{glyph}</span>;
  });
}

export function LiveEffectDisplay({ event, onClose, onDisable }) {
  const [lang] = useLang();
  if (!event || !['snow','confetti','hearts','white'].includes(event.effect)) return null;
  const kind = event.effect;
  const title = kind === 'hearts' ? 'ПОЗДРАВЛЯЮ' : kind === 'white' ? 'ЛОХ' : effectText(lang, kind).toUpperCase();
  return createPortal(
    <div className={'arena-live-effects arena-live-effects--' + kind} data-testid="live-effect"
      data-effect={kind} aria-live="polite">
      <div className="arena-effect-rain" aria-hidden="true"><ParticleRain kind={kind} /></div>
      <div className="arena-effect-title"><span>{title}</span></div>
      <div className="arena-effect-controls" aria-label={effectText(lang,'preference')}>
        <button type="button" onClick={onDisable} className="arena-effect-control">{effectText(lang,'disable')}</button>
        <button type="button" onClick={onClose} className="arena-effect-control" aria-label={effectText(lang,'close')} data-testid="live-effect-close">×</button>
      </div>
    </div>,
    document.body
  );
}

export default function LiveEffects({ player }) {
  const nick = player?.nick || player?.nickname;
  const enabled = useEffectsPreference();
  const [event, setEvent] = useState(null);
  const recent = useRef(new Set());

  // A new component or account gets its own tab instance; server only delivers
  // to the instances that were active at broadcast time, never to future users.
  const instance = useRef({ nick: null, id: null });
  if (instance.current.nick !== nick) {
    instance.current = { nick, id: nick ? newEffectsClientId() : null };
    recent.current.clear();
  }

  useEffect(() => {
    setEvent(null);
    const id = instance.current.id;
    if (!nick || !id) return;
    let alive = true;
    let timer = null;
    let controller = null;
    const stopRequest = () => {
      clearTimeout(timer);
      timer = null;
      controller?.abort();
      controller = null;
    };
    const beat = async () => {
      stopRequest();
      const request = new AbortController();
      controller = request;
      const active = enabled && document.visibilityState === 'visible';
      if (!active && alive) setEvent(null);
      try {
        const incoming = validEffect(await pollLiveEffect(id, active, request.signal));
        if (alive && !request.signal.aborted && active && document.visibilityState === 'visible' &&
            incoming && !recent.current.has(incoming.id)) {
          recent.current.add(incoming.id);
          // Keep the duplicate-protection set bounded; server already sends each event once.
          if (recent.current.size > 64) recent.current.delete(recent.current.values().next().value);
          setEvent({ ...incoming, recipient: nick });
        }
      } catch {
        // Optional cosmetics must never disrupt the game or display a network error.
      } finally {
        if (alive && controller === request) {
          controller = null;
          if (enabled && document.visibilityState === 'visible') timer = setTimeout(beat, 4000);
        }
      }
    };
    const visibility = () => {
      if (document.visibilityState !== 'visible') setEvent(null);
      void beat();
    };
    document.addEventListener('visibilitychange', visibility);
    void beat();
    return () => {
      alive = false;
      stopRequest();
      document.removeEventListener('visibilitychange', visibility);
      // Best effort: hidden/unmounted tabs are also expired by the server.
      void pollLiveEffect(id, false).catch(() => {});
    };
  }, [nick, enabled]);

  useEffect(() => {
    if (!event) return;
    const timer = setTimeout(() => setEvent(null), event.duration_ms);
    const escape = e => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        setEvent(null);
      }
    };
    document.addEventListener('keydown', escape, true);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('keydown', escape, true);
    };
  }, [event]);

  if (!nick || !enabled || !event || event.recipient !== nick) return null;
  return <LiveEffectDisplay event={event} onClose={() => setEvent(null)}
    onDisable={() => { setEvent(null); setEffectsEnabled(false); }} />;
}
