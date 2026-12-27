import React from 'react';
import { LockKeyhole, Trophy } from 'lucide-react';
import { t, useLang } from '../../lib/i18n';

const isMap = value => Boolean(value && typeof value === 'object' && !Array.isArray(value));

export function achievementDataReady(defs, state) {
  return Array.isArray(defs?.achievements) && defs.achievements.length > 0 &&
    isMap(state?.unlocked) && !state?.offline;
}

export function achievementRows(defs, state) {
  const list = Array.isArray(defs?.achievements) ? defs.achievements : [];
  const unlocked = isMap(state?.unlocked) ? state.unlocked : {};
  const progress = isMap(state?.progress) ? state.progress : {};
  const seen = new Set();
  return list.filter(def => {
    const id = def?.id;
    if (typeof id !== 'string' || !id || seen.has(id)) return false;
    seen.add(id);
    return true;
  }).sort((a,b) => Number(!!a.secret) - Number(!!b.secret)).map(def => {
    const isUnlocked = Object.prototype.hasOwnProperty.call(unlocked, def.id) && Boolean(unlocked[def.id]);
    if (def.secret) return { id: def.id, secret: true, isUnlocked, target: null, value: null, percent: null,
      revealed: isUnlocked && isMap(state?.revealed?.[def.id]) ? state.revealed[def.id] : null };
    const target = Number.isFinite(def.target) && def.target > 0 ? Math.floor(def.target) : null;
    // The catalog contains targets, not player progress. Missing counters are unknown.
    const raw = Object.prototype.hasOwnProperty.call(progress, def.id) ? progress[def.id] : null;
    const value = target && isUnlocked ? target : target && Number.isFinite(raw) ? Math.min(target, Math.max(0, Math.floor(raw))) : null;
    const percent = target && value != null ? Math.min(100, Math.round(100 * value / target)) : null;
    return { ...def, isUnlocked, target, value, percent };
  });
}

export function AchievementCount({ status, defs, state }) {
  if (status !== 'ready') return <span aria-hidden="true">—</span>;
  const rows = achievementRows(defs, state);
  return <span data-testid="achievement-count">{rows.filter(row => row.isUnlocked).length}/{rows.length}</span>;
}

function words(row, field, lang) {
  if (row.secret) {
    const details = row.isUnlocked && (row.revealed?.[lang] || row.revealed?.en);
    if (field === 'title') return details?.title || t('achievements.secretTitle') || 'Secret achievement';
    if (field === 'cond') return details?.condition || '';
    return '';
  }
  return t('achievements.items.' + row.id + '.' + field) ||
    (field === 'title' ? row.title || row.id : field === 'cond' ? row.condition || row.desc || '' : '');
}

export default function AchievementCatalog({ status, defs, state, onRetry, compact = false }) {
  const lang = useLang()?.[0] || 'en';
  if (status === 'loading') {
    return <p className="text-slate-400 text-xs text-center py-8" role="status">{t('profile.loading')}</p>;
  }
  if (status === 'error') {
    return <div className="text-slate-300 text-xs text-center py-8" role="alert">
      <p>{t('common.failed')}</p>
      <button type="button" className="neon-btn mt-3" onClick={onRetry}>{t('leaderboard.refresh')}</button>
    </div>;
  }
  const rows = achievementRows(defs, state);
  if (!rows.length) return <p className="text-slate-400 text-xs text-center py-8">{t('leaderboard.noRecords')}</p>;
  return <div className={compact ? 'grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2' : 'grid grid-cols-1 sm:grid-cols-2 gap-2'} data-testid="achievement-catalog">
    {rows.map(row => {
      const title = words(row, 'title', lang);
      const condition = words(row, 'cond', lang);
      const description = words(row, 'desc', lang);
      return <article key={row.id} data-testid={'achievement-' + row.id}
        className={'group glass-panel rounded-lg p-3 flex items-start gap-3 ' + (row.isUnlocked ? '' : 'opacity-75')}>
        <div className={'w-10 h-10 shrink-0 rounded-lg border flex items-center justify-center ' +
          (row.isUnlocked ? 'border-[#FFD700]/50 bg-[#FFD700]/10' : 'border-white/10 bg-black/20')}>
          {row.secret && !row.isUnlocked ? <LockKeyhole size={compact ? 14 : 16} className="text-slate-500"/> : <Trophy size={compact ? 14 : 16} className={row.isUnlocked ? 'neon-gold' : 'text-slate-500'} />}
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-display tracking-[0.12em] uppercase text-slate-200 break-words">{title}</div>
          {condition && <div className="text-[11px] font-mono text-slate-300 leading-snug mt-1">{condition}</div>}
          {description && <div className="text-[11px] font-mono text-slate-400 leading-snug mt-1">{description}</div>}
          {row.target != null && row.value != null && <div className="mt-2">
            <div className="flex items-center justify-between mb-1 text-[10px] font-mono text-slate-400">
              <span>{row.value}/{row.target}</span><span>{row.percent}%</span>
            </div>
            <div role="progressbar" aria-label={title} aria-valuemin={0} aria-valuemax={row.target} aria-valuenow={row.value}
              className="h-1.5 bg-black/30 rounded-full overflow-hidden">
              <div className={'h-full ' + (row.isUnlocked ? 'bg-[#FFD700]' : 'bg-[#00E5FF]')} style={{width: row.percent + '%'}}/>
            </div>
          </div>}
          {row.target != null && row.value == null && <div className="text-[10px] font-mono text-slate-400 mt-2"
            title={t('achievements.progressUnavailable') || t('common.failed')}>
            —/{row.target} · {t('achievements.progressUnavailable') || t('common.failed')}
          </div>}
          {row.isUnlocked && <div className="text-[10px] font-mono neon-gold mt-2">{t('achievements.unlocked')}</div>}
        </div>
      </article>;
    })}
  </div>;
}
