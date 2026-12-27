import React, { useEffect, useState } from 'react';
import { Swords, Loader2, X, Clock } from 'lucide-react';
import { BATTLE_CONFIGS, battleOpponent } from '../../lib/matchmaking';
import { t, useLang } from '../../lib/i18n';

function MatchmakingClock({ startedAt }) {
  const elapsed = () => Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
  const [seconds,setSeconds] = useState(elapsed);
  useEffect(() => {
    setSeconds(elapsed());
    const timer=setInterval(() => setSeconds(elapsed()),250);
    return () => clearInterval(timer);
    // startedAt identifies the beginning of a new request.
  },[startedAt]); // eslint-disable-line react-hooks/exhaustive-deps
  const minutes = Math.floor(seconds/60);
  const text = String(minutes).padStart(2,'0') + ':' + String(seconds%60).padStart(2,'0');
  return <span className="font-mono tabular-nums neon-gold whitespace-nowrap" data-testid="matchmaking-time" aria-label={t('game.time')}>{text}</span>;
}

const titleFor = kind => t(kind === 'ranked' ? 'battles.rankedTitle' : 'battles.simpleTitle');
function MatchState({ view, playerName }) {
  const opponent = battleOpponent(view?.lobby,playerName);
  return t(view.phase === 'cancelling' ? 'battles.cancelling' : view.phase === 'cancel_error' ? 'battles.cancelFailed' : opponent ? 'battles.found' : 'battles.searching');
}

function CancelButton({ view, cancel, compact = false }) {
  return <button type="button" disabled={view.phase === 'cancelling'}
    className={'neon-btn neon-btn-coral flex items-center justify-center gap-1.5 shrink-0 disabled:opacity-50 ' + (compact ? 'px-2.5 py-2 text-[10px]' : '')}
    onClick={() => cancel()} data-testid="cancel-matchmaking-btn">
    <X size={12}/>{t(view.phase === 'cancelling' ? 'battles.cancelling' : 'battles.cancel')}
  </button>;
}

function MatchmakingNotice({ error, dismiss }) {
  return <div role="alert" className="flex items-start gap-2 text-xs neon-coral" data-testid="matchmaking-error">
    <span className="flex-1">{t(error)}</span>
    <button type="button" className="pill shrink-0" onClick={dismiss} aria-label={t('common.close')}><X size={12}/></button>
  </div>;
}

export function MatchmakingTray({ matchmaking, playerName, onOpenBattles }) {
  useLang();
  const { view,error,cancel,dismissError } = matchmaking;
  if (!view && !error) return null;
  return <aside
    className="fixed left-1/2 -translate-x-1/2 z-[80] max-w-[430px] glass-panel rounded-xl border border-[#00E5FF]/30 shadow-2xl p-3"
    style={{width:'calc(100% - 24px)',bottom:'max(12px, env(safe-area-inset-bottom))'}}
    data-testid="matchmaking-tray">
    {view ? <>
      <div className="flex items-center gap-2">
        <Loader2 size={16} className="neon-cyan animate-spin shrink-0" />
        <button type="button" className="min-w-0 flex-1 text-left" onClick={onOpenBattles} data-testid="matchmaking-open-battles">
          <div className="text-[11px] font-display font-bold neon-cyan truncate"><MatchState view={view} playerName={playerName} /></div>
          <div className="text-[10px] font-mono text-slate-400 truncate">{titleFor(view.kind)}</div>
        </button>
        <MatchmakingClock startedAt={view.startedAt} />
        <CancelButton view={view} cancel={cancel} compact/>
      </div>
      {view.notice && <div role="status" className="text-[10px] neon-coral mt-2">{t(view.notice)}</div>}
    </> : <MatchmakingNotice error={error} dismiss={dismissError}/>}
  </aside>;
}

export default function BattlesView({ matchmaking, player }) {
  const { view,error,begin,cancel,dismissError } = matchmaking;
  const opponent = battleOpponent(view?.lobby,player?.nick);
  useLang();

  return (
    <div className="max-w-[1600px] mx-auto w-full px-4 md:px-6 pb-10" data-testid="battles-view">
      <div className="glass-panel rounded-xl p-6 mb-6">
        <h2 className="font-display text-2xl md:text-3xl font-black tracking-tight neon-cyan mt-1 flex items-center gap-3">
          <Swords size={26} className="neon-coral" /> {t('battles.title')}
        </h2>
        <p className="text-xs text-slate-400 mt-1">{t('battles.blurb')}</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mb-6">
        <BattleCard title={t('battles.simpleTitle')} subtitle={t('battles.simpleSubtitle')} color="cyan"
          config={BATTLE_CONFIGS.simple} disabled={!!view} onFind={() => begin('simple')} testid="start-simple-battle" />
        <BattleCard title={t('battles.rankedTitle')} subtitle={t('battles.rankedSubtitle')} color="coral"
          config={BATTLE_CONFIGS.ranked} disabled={!!view} onFind={() => begin('ranked')} testid="start-ranked-battle" rating={player?.rating} />
      </div>

      {view && <div className="glass-panel rounded-xl p-6" data-testid="matchmaking-panel">
        <div className="flex items-center gap-3 mb-4">
          <Loader2 size={18} className="neon-cyan animate-spin" />
          <div className="min-w-0 flex-1">
            <h3 className="font-display text-lg font-bold neon-cyan"><MatchState view={view} playerName={player?.nick}/></h3>
            <div className="text-xs text-slate-400">{titleFor(view.kind)}</div>
          </div>
          <Clock size={14} className="neon-gold"/>
          <MatchmakingClock startedAt={view.startedAt}/>
        </div>
        <div className="grid grid-cols-2 gap-3 mb-4">
          <div className="glass-panel-light rounded-lg p-3 min-w-0" data-testid="matchmaking-you">
            <div className="text-[9px] tracking-[0.2em] text-slate-400 font-display uppercase">{t('battles.you')}</div>
            <div className="font-mono text-sm md:text-lg font-bold text-slate-200 break-words">{player?.nick || '-'}</div>
          </div>
          <div className="glass-panel-light rounded-lg p-3 min-w-0" data-testid="matchmaking-opponent">
            <div className="text-[9px] tracking-[0.2em] text-slate-400 font-display uppercase">{t('battles.publicOpponent')}</div>
            <div className={'font-mono text-sm md:text-lg font-bold break-words ' + (opponent ? 'neon-lime' : 'text-slate-500')}>
              {opponent || t('battles.waiting')}
            </div>
          </div>
        </div>
        <CancelButton view={view} cancel={cancel}/>
        {view.notice && <div role="status" className="mt-3 text-xs neon-coral">{t(view.notice)}</div>}
      </div>}
      {error && !view && <div className="glass-panel rounded-xl p-4"><MatchmakingNotice error={error} dismiss={dismissError}/></div>}
    </div>
  );
}

function BattleCard({ title, subtitle, color, config, onFind, testid, rating, disabled }) {
  const colorClass = { cyan: 'neon-cyan', coral: 'neon-coral' }[color];
  const borderClass = { cyan: 'border-[#00E5FF]/30 hover:border-[#00E5FF]/70', coral: 'border-[#FF2A6D]/30 hover:border-[#FF2A6D]/70' }[color];
  return (
    <div className={`glass-panel rounded-xl p-6 border-2 transition-all ${borderClass}`}>
      <div className={`flex items-center gap-3 mb-3 ${colorClass}`}>
        <Swords size={20} />
        <div>
          <div className="font-display text-xl font-black tracking-tight">{title}</div>
          <div className="text-[10px] tracking-[0.2em] uppercase text-slate-500 font-display">{subtitle}</div>
        </div>
      </div>
      <div className="grid grid-cols-3 gap-2 mt-4 mb-5">
        <StatBox label={t('battles.field')} value={`${config.rows}×${config.cols}`} />
        <StatBox label={t('battles.mines')} value={config.mines} />
        <StatBox label={t('battles.lives')} value={config.lives} />
      </div>
      {rating !== undefined && (
        <div className="glass-panel-light rounded-lg px-4 py-2 mb-4 flex items-center justify-between">
          <span className="text-[10px] tracking-[0.25em] uppercase text-slate-400 font-display">{t('battles.yourRating')}</span>
          <span className="neon-gold font-mono text-lg font-bold">{rating || 500}</span>
        </div>
      )}
      <button onClick={onFind} disabled={disabled} className="neon-btn w-full flex items-center justify-center gap-2 py-3 disabled:opacity-50" data-testid={testid}>
        <Swords size={14} /> {t('battles.findOpponent')}
      </button>
    </div>
  );
}

function StatBox({ label, value }) {
  return (
    <div className="glass-panel-light rounded-lg p-2 text-center">
      <div className="text-[9px] tracking-[0.25em] uppercase text-slate-400 font-display">{label}</div>
      <div className="font-mono font-bold neon-cyan">{value}</div>
    </div>
  );
}
