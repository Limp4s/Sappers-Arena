import React, { useEffect, useState } from 'react';
import { Trophy, X } from 'lucide-react';
import { fetchAchievementDefs, fetchMyAchievements, getStoredNickname } from '../../lib/player';
import { t, useLang } from '../../lib/i18n';
import AchievementCatalog, { AchievementCount, achievementDataReady } from '../ui/AchievementCatalog';

export default function AchievementsModal({ open, onClose }) {
  const [result, setResult] = useState({ status: 'loading', defs: null, mine: null, account: null });
  const [retry, setRetry] = useState(0);
  const account = getStoredNickname();
  useLang();

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setResult({ status: 'loading', defs: null, mine: null, account });
    Promise.all([fetchAchievementDefs(), fetchMyAchievements()])
      .then(([defs, mine]) => {
        if (!alive) return;
        setResult(achievementDataReady(defs, mine)
          ? { status: 'ready', defs, mine, account }
          : { status: 'error', defs: null, mine: null, account });
      })
      .catch(() => {
        if (alive) setResult({ status: 'error', defs: null, mine: null, account });
      });
    return () => { alive = false; };
  }, [open, account, retry]);

  if (!open) return null;
  const { defs, mine } = result;
  const status = result.account === account ? result.status : 'loading';
  return (
    <div className="fixed inset-0 z-[90] flex items-center justify-center px-4 py-8" role="dialog" aria-modal="true" aria-label={t('achievements.title')} data-testid="achievements-modal">
      <div className="absolute inset-0 bg-black/70" onClick={onClose} />
      <div className="relative w-full max-w-[820px] max-h-[calc(100dvh-64px)] glass-panel rounded-2xl border border-white/10 p-4 md:p-5 overflow-hidden flex flex-col">
        <div className="flex items-center gap-2">
          <Trophy size={14} className="neon-gold" />
          <div className="font-display text-xs font-bold tracking-[0.25em] uppercase text-slate-200">{t('achievements.title')}</div>
          <div className="ml-auto text-[11px] font-mono text-slate-400">
            <AchievementCount status={status} defs={defs} state={mine} />
          </div>
          <button onClick={onClose} className="ml-2 w-8 h-8 rounded-lg border border-white/10 bg-black/20 flex items-center justify-center hover:border-white/20" aria-label={t('common.close')}>
            <X size={14} className="text-slate-300" />
          </button>
        </div>
        <div className="mt-4 overflow-auto pr-1 min-h-0">
          <AchievementCatalog status={status} defs={defs} state={mine} onRetry={() => setRetry(v => v + 1)} />
        </div>
      </div>
    </div>
  );
}
