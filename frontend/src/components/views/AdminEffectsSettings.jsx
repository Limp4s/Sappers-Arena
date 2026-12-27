import React, { useEffect, useState } from 'react';
import { useLang } from '../../lib/i18n';
import { effectText } from '../../lib/liveEffectsText';
import { EFFECT_KINDS, broadcastLiveEffect } from '../../lib/liveEffects';

const icons = { snow: '❄', confetti: '🎉', hearts:'♥', white:'□' };
export default function AdminEffectsSettings() {
  const [lang] = useLang();
  const [selected, setSelected] = useState('snow');
  const [busy, setBusy] = useState(false);
  const [until, setUntil] = useState(0);
  const [clock, setClock] = useState(Date.now);
  const [notice, setNotice] = useState(null);
  const remaining = Math.max(0, Math.ceil((until - clock) / 1000));
  useEffect(() => {
    if (!until) return;
    const timer = setInterval(() => {
      const now = Date.now();
      setClock(now);
      if (now >= until) setUntil(0);
    }, 250);
    return () => clearInterval(timer);
  }, [until]);
  const send = async () => {
    if (busy || remaining) return;
    setBusy(true);
    setNotice(null);
    try {
      const result = await broadcastLiveEffect(selected);
      setNotice(result.recipients ? { key:'sent', n:result.recipients } : { key:'empty' });
      const now = Date.now();
      setClock(now);
      setUntil(now + Math.max(0, Number(result.cooldown_seconds || 0)) * 1000);
    } catch (e) {
      if (e?.response?.status === 429) {
        const retry = Math.max(1, Math.min(60, Number(e.response?.headers?.['retry-after']) || 20));
        const now = Date.now();
        setClock(now);
        setUntil(now + retry * 1000);
      } else {
        setNotice({ key:'failed', error: true });
      }
    } finally { setBusy(false); }
  };

  return (
    <section className="glass-panel-light rounded-lg p-4 space-y-3" data-testid="admin-live-effects">
      <h2 className="font-display text-lg font-bold neon-cyan">{effectText(lang,'title')}</h2>
      <p className="text-sm text-slate-400">{effectText(lang,'intro')}</p>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" role="group" aria-label={effectText(lang,'title')}>
        {EFFECT_KINDS.map(kind => (
          <button type="button" key={kind} className={'neon-btn flex flex-col gap-1 items-center px-2 py-4 ' + (selected === kind ? 'border-cyan-300' : 'opacity-70')}
            onClick={() => setSelected(kind)} aria-pressed={selected === kind} data-testid={'effect-option-'+kind}>
            <span aria-hidden="true" className="text-xl">{icons[kind]}</span>
            <span className="text-xs">{effectText(lang,kind)}</span>
          </button>
        ))}
      </div>
      <button type="button" onClick={send} disabled={busy || remaining > 0}
        className="neon-btn w-full py-3 disabled:opacity-50" data-testid="launch-live-effect">
        {remaining ? effectText(lang,'wait',remaining) : effectText(lang,'send')}
      </button>
      {notice && <p role="status" className={'text-sm ' + (notice.error ? 'text-red-400' : 'text-slate-300')}>{effectText(lang,notice.key,notice.n)}</p>}
    </section>
  );
}
