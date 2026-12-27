import React, { useEffect, useState, useCallback, useRef } from 'react';
import axios from 'axios';
import { Trophy, Crown, Shield, Sparkles, RefreshCw } from 'lucide-react';
import { isAdminNick, isOwnerNick } from '../../lib/player';
import { t, useLang } from '../../lib/i18n';
import PlayerProfileModal from '../modals/PlayerProfileModal';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL ||
  (['localhost', '127.0.0.1'].includes(window.location.hostname) ? 'http://localhost:8000' : 'https://Sappers-Arena-backend.onrender.com');
const API = `${BACKEND_URL}/api`;
const SCOPES = [
  { key: 'campaign', label: 'tabs.campaign' }, { key: 'battle_simple', label: 'tabs.battles' },
  { key: 'battle_ranked', label: 'battles.rankedTitle' }, { key: 'custom', label: 'tabs.custom' },
];
const RANKS = ['wood', 'stone', 'bronze', 'iron', 'gold', 'diamond', 'top500'];
const cache = new Map();

function useLeaderboard(key) {
  const [snapshot, setSnapshot] = useState(null);
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision(r => r + 1), []);
  const requestId = useRef(0);
  useEffect(() => {
    if (!key) return;
    let active = true;
    let controller;
    let timer;
    function load() {
      if (!active || controller) return;
      const id = ++requestId.current;
      const prev = cache.get(key);
      setSnapshot({ key, rows: prev || [], ready: !!prev, loading: true, error: false });
      controller = new AbortController();
      const ranked = key === 'battle_ranked';
      axios.get(`${API}/leaderboard${ranked ? '/ranked' : ''}`, {
        params: ranked ? { limit: 500 } : { limit: 20, mode: key },
        signal: controller.signal, timeout: 18000,
      }).then(({ data }) => {
        if (!active || id !== requestId.current) return;
        if (!Array.isArray(data)) throw new Error('Invalid leaderboard response');
        const rows = data.filter(row => row && typeof row === 'object');
        cache.set(key, rows);
        setSnapshot({ key, rows, ready: true, loading: false, error: false });
      }).catch(() => {
        if (!active || id !== requestId.current) return;
        const old = cache.get(key);
        setSnapshot({ key, rows: old || [], ready: !!old, loading: false, error: true });
      }).finally(() => {
        controller = null;
        if (active) timer = window.setTimeout(load, 60000);
      });
    }
    load();
    return () => { active = false; requestId.current += 1; controller?.abort(); window.clearTimeout(timer); };
  }, [key, revision]);
  const last = cache.get(key);
  return { ...(snapshot?.key === key ? snapshot : { rows: last || [], ready: !!last, loading: true, error: false }), refresh };
}
function leagueOf(row) {
  const supplied = String(row.league || '').toLowerCase();
  if (RANKS.includes(supplied)) return supplied;
  const r = Number(row.rating ?? 500);
  if (r < 1000) return 'wood';
  if (r < 1500) return 'stone';
  if (r < 2500) return 'bronze';
  if (r < 4500) return 'iron';
  if (r < 8500) return 'gold';
  if (r <= 10000) return 'diamond';
  return 'top500';
}
const nameOf = row => String(row.nickname || row.player_name || '');
const numberText = value => value == null || !Number.isFinite(Number(value)) ? '–' : Number(value).toLocaleString();
const rankColor = i => i === 0 ? 'neon-gold' : i === 1 ? 'neon-cyan' : i === 2 ? 'neon-coral' : 'text-slate-400';
function PlayerName({ name, league, onOpen, index }) {
  return <button type="button" className="arena-lb-name" disabled={!name} onClick={() => onOpen(name)} data-testid={index == null ? undefined : `lb-open-profile-${index}`}>
    {league && <img src={`/ranks/${league}.png`} alt=""/>}<span>{name || '–'}</span>
    {(isOwnerNick?.(name) || isAdminNick?.(name)) && <Crown size={13} className="neon-gold shrink-0"/>}
  </button>;
}
function Refresh({ board }) {
  return <button type="button" onClick={board.refresh} className="arena-lb-refresh" title={t('leaderboard.refresh')} aria-label={t('leaderboard.refresh')} disabled={board.loading}><RefreshCw size={16}/></button>;
}
function BoardState({ board, emptyText }) {
  return <div role="status" aria-live="polite">
    {board.error && <div className="arena-lb-status arena-lb-error">{t('common.failed')} <Refresh board={board}/></div>}
    {!board.ready && !board.error && <div className="arena-lb-status">{t('leaderboard.loading')}</div>}
    {board.ready && !board.rows.length && !board.error && <div className="arena-lb-status"><Sparkles size={18}/>{emptyText}</div>}
  </div>;
}
export default function LeaderboardView() {
  const [scope, setScope] = useState('campaign');
  const [viewNick, setViewNick] = useState(null);
  useLang();
  const rankedBoard = useLeaderboard('battle_ranked');
  const standardBoard = useLeaderboard(scope === 'battle_ranked' ? null : scope);
  const ranked = scope === 'battle_ranked';
  const campaign = scope === 'campaign';
  const board = ranked ? rankedBoard : standardBoard;
  const scopeLabel = t(SCOPES.find(s => s.key === scope).label);
  return <section className="arena-lb max-w-[1600px] mx-auto w-full px-4 md:px-6 pb-10" data-testid="leaderboard-view">
    <header className="arena-lb-header glass-panel rounded-xl p-6">
      <h2><Trophy size={26} className="neon-gold"/>{t('leaderboard.title')}</h2>
      <div className="arena-lb-scopes">
        {SCOPES.map(s => <button type="button" key={s.key} className={scope === s.key ? 'active' : ''} onClick={() => setScope(s.key)} aria-pressed={scope === s.key} data-testid={`scope-${s.key}`}>{t(s.label)}</button>)}
      </div>
    </header>
    <div className={'arena-lb-grid' + (ranked ? ' arena-lb-grid-single' : '')}>
      <section className="arena-lb-panel glass-panel">
        <div className="arena-lb-panel-title"><h3>{ranked ? t('leaderboard.topRanked') : t('leaderboard.top')} · {scopeLabel}</h3><Refresh board={board}/></div>
        <BoardState board={board} emptyText={t('leaderboard.noRecords')}/>
        <div className="arena-lb-scroll" data-testid="leaderboard-list" aria-busy={board.loading}>
          <table className={campaign ? 'arena-lb-table campaign' : 'arena-lb-table'}>
            <thead><tr>
              <th scope="col">#</th><th scope="col">{t('leaderboard.name')}</th>
              {ranked ? <><th scope="col">{t('leaderboard.rank')}</th><th scope="col">{t('common.rating')}</th></> : <>
                {campaign && <th scope="col">{t('leaderboard.lvl')}</th>}
                <th scope="col">{t('leaderboard.score')}</th>
                {campaign && <th scope="col">{t('leaderboard.lives')}</th>}
                <th scope="col">{t('leaderboard.time')}</th>
              </>}
            </tr></thead>
            <tbody>{board.rows.map((row, i) => {
              const name = nameOf(row), league = ranked ? leagueOf(row) : null;
              return <tr key={ranked ? (row.player_uuid || name || i) : (row.id || `${name}-${i}`)} data-testid={`lb-entry-${i}`}>
                <td className={rankColor(i)}>{i+1}</td><td><PlayerName name={name} league={league} onOpen={setViewNick} index={i}/></td>
                {ranked ? <><td>{league}</td><td className="neon-gold">{numberText(row.rating ?? 500)}</td></> : <>
                  {campaign && <td className="neon-lime">{numberText(row.level_id)}</td>}
                  <td className="neon-cyan">{numberText(row.score)}</td>
                  {campaign && <td data-testid={`lb-lives-remaining-${i}`}><span className="neon-lime">{numberText(row.lives_remaining)}</span><span className="text-slate-400">/{numberText(row.lives_total)}</span></td>}
                  <td>{row.time_seconds == null ? '–' : `${numberText(row.time_seconds)}s`}</td>
                </>}
              </tr>;
            })}</tbody>
          </table>
        </div>
      </section>
      {!ranked && <aside className="arena-lb-panel glass-panel" data-testid="ranked-players-card">
        <div className="arena-lb-panel-title"><h3><Shield size={17} className="neon-gold"/>{t('leaderboard.topRanked')}</h3></div>
        <BoardState board={rankedBoard} emptyText={t('leaderboard.noRankedRunsYet')}/>
        <div className="arena-lb-ranked" data-testid="ranked-players-list" aria-busy={rankedBoard.loading}>
          {rankedBoard.rows.map((row, i) => <div key={row.player_uuid || nameOf(row) || i} className="arena-lb-ranked-row">
            <strong className={rankColor(i)}>{i+1}</strong><PlayerName name={nameOf(row)} league={leagueOf(row)} onOpen={setViewNick}/><strong className="neon-gold">{numberText(row.rating ?? 500)}</strong>
          </div>)}
        </div>
      </aside>}
    </div>
    {viewNick && <PlayerProfileModal nickname={viewNick} onClose={() => setViewNick(null)}/>}
  </section>;
}
