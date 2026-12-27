import React, { useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { X, Trophy, User, Clock, Crown, Users, Plus, Check, ChevronDown, UserPlus } from 'lucide-react';
import { fetchPlayer, isOwnerNick, getStoredNickname, sendFriendRequest, removeFriend, fetchAchievementDefs, fetchPlayerAchievements } from '../../lib/player';
import { t, useLang } from '../../lib/i18n';
import AchievementCatalog, { AchievementCount, achievementDataReady } from '../ui/AchievementCatalog';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || 'https://Sappers-Arena-backend.onrender.com';
const API = `${BACKEND_URL}/api`;

export default function PlayerProfileModal({ nickname, playerNum, onClose }) {
  const [player, setPlayer] = useState(null);
  const [stats, setStats] = useState(null);
  const [achievementState, setAchievementState] = useState({ status: 'loading', defs: null, state: null, owner: null });
  const [achievementRetry, setAchievementRetry] = useState(0);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);
  const [isFriend, setIsFriend] = useState(false);
  const [addingFriend, setAddingFriend] = useState(false);
  const [bestTimesExpanded, setBestTimesExpanded] = useState(false);
  const [bestTimes, setBestTimes] = useState([]);
  const myNick = getStoredNickname();
  useLang();

  const titleNick = useMemo(() => {
    if (player?.nickname) return player.nickname;
    return nickname || '—';
  }, [player?.nickname, nickname]);

  const prettyPlayerId = useMemo(() => {
    const n = player?.player_num;
    if (typeof n === 'number' && Number.isFinite(n)) {
      const v = Math.max(0, Math.floor(n));
      return String(v).padStart(8, '0');
    }
    return '—';
  }, [player?.player_num]);

  const rankIconSrc = (league) => {
    const map = {
      wood: '/ranks/wood.png',
      stone: '/ranks/stone.png',
      bronze: '/ranks/bronze.png',
      iron: '/ranks/iron.png',
      gold: '/ranks/gold.png',
      diamond: '/ranks/diamond.png',
      top500: '/ranks/top500.png',
    };
    return map[String(league || '').toLowerCase()] || null;
  };

  useEffect(() => {
    let alive = true;
    const run = async () => {
      setLoading(true);
      setErr(null);
      setIsFriend(false);
      setPlayer(null);
      setStats(null);
      setBestTimes([]);
      try {
        let p;
        if (playerNum != null && playerNum !== '' && !Number.isNaN(Number(playerNum))) {
          const res = await axios.get(`${API}/players/by-num/${encodeURIComponent(String(playerNum))}`);
          p = res.data;
        } else {
          p = await fetchPlayer(String(nickname || '').trim());
        }
        if (!alive) return;
        setPlayer(p);
        try {
          const nm = String(p?.nickname || nickname || '').trim();
          if (nm) {
            const st = await axios.get(`${API}/stats/player`, { params: { name: nm } });
            if (!alive) return;
            setStats(st.data);

            // Load best times from leaderboard
            try {
              const lbRes = await axios.get(`${API}/leaderboard`, { params: { player_name: nm } });
              if (!alive) return;
              const runs = lbRes?.data || [];
              const wonRuns = runs.filter(r => r.won && r.time_seconds > 0);
              const sorted = wonRuns.sort((a, b) => a.time_seconds - b.time_seconds).slice(0, 10);
              setBestTimes(sorted);
            } catch {
              setBestTimes([]);
            }
          }
        } catch {
          if (!alive) return;
          setStats(null);
        }

      } catch (e2) {
        if (!alive) return;
        setErr(e2?.response?.data?.detail || 'Failed');
      } finally {
        if (!alive) return;
        setLoading(false);
      }
    };
    run();
    return () => { alive = false; };
  }, [nickname, playerNum]);

  const achOwner = String(player?.nickname || '').trim();
  useEffect(() => {
    if (!achOwner) return;
    let alive = true;
    setAchievementState({ status: 'loading', defs: null, state: null, owner: achOwner });
    Promise.all([fetchAchievementDefs(), fetchPlayerAchievements(achOwner)])
      .then(([defs, state]) => {
        if (!alive) return;
        setAchievementState(achievementDataReady(defs, state)
          ? { status: 'ready', defs, state, owner: achOwner }
          : { status: 'error', defs: null, state: null, owner: achOwner });
      })
      .catch(() => {
        if (alive) setAchievementState({ status: 'error', defs: null, state: null, owner: achOwner });
      });
    return () => { alive = false; };
  }, [achOwner, achievementRetry]);

  const ratingText = String(player?.rating ?? '—');
  const leagueText = String(player?.league || '').toUpperCase();
  const owner = isOwnerNick?.(player?.nickname);
  const achStatus = achievementState.owner === achOwner ? achievementState.status : 'loading';

  const canAddFriend = myNick && player?.nickname && myNick.toLowerCase() !== player.nickname.toLowerCase();

  const handleSendFriendRequest = async () => {
    if (!canAddFriend || addingFriend) return;
    setAddingFriend(true);
    try {
      const result = await sendFriendRequest(player.nickname);
      if (result.already_friend) {
        setIsFriend(true);
      } else if (result.already_requested) {
        // Request already sent
      } else if (result.auto_accepted) {
        setIsFriend(true);
      }
    } catch {
      // Silent fail for now
    } finally {
      setAddingFriend(false);
    }
  };

  return (
    <div className="modal-backdrop" data-testid="player-profile-modal">
      <div className="glass-panel slide-up rounded-2xl p-6 max-w-4xl w-[96%] max-h-[85vh] flex flex-col overflow-hidden">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h3 className="font-display text-xl font-black neon-cyan flex items-center gap-2">
              <User size={18} /> {titleNick}
            </h3>
            {prettyPlayerId !== '—' && (
              <div className="mt-1 text-[10px] tracking-[0.25em] uppercase text-slate-500 font-display">
                {t('profile.playerId')}: <span className="font-mono text-white/90 drop-shadow-[0_0_6px_rgba(255,255,255,0.35)]">{prettyPlayerId}</span>
              </div>
            )}
            {!!player?.is_admin && (
              <div className="mt-1">
                <span className="inline-flex items-center gap-1 text-[11px] neon-gold font-display tracking-[0.25em] bg-[#FFD700]/10 border border-[#FFD700]/50 px-2 py-0.5 rounded">
                  <Crown size={11} className="neon-gold" /> {owner ? t('admin.ownerTitle') : t('admin.adminTitle')}
                </span>
              </div>
            )}
          </div>
          <div className="flex items-center gap-2">
            {canAddFriend && (
              <button
                onClick={handleSendFriendRequest}
                disabled={addingFriend}
                className={`w-12 h-12 rounded-lg flex items-center justify-center transition-all ${
                  isFriend
                    ? 'bg-green-600/20 border border-green-500/50 text-green-400 hover:bg-green-600/30'
                    : 'bg-cyan-600/20 border border-cyan-500/50 text-cyan-400 hover:bg-cyan-600/30'
                }`}
              >
                {isFriend ? <Check size={20} /> : <UserPlus size={20} />}
              </button>
            )}
            <button onClick={onClose} className="text-slate-400 hover:text-white" data-testid="close-player-profile-btn"><X size={18} /></button>
          </div>
        </div>

        <div className="flex-1 overflow-auto pr-1">
          {loading ? (
            <div className="text-slate-500 text-xs text-center py-10">{t('profile.loading')}</div>
          ) : err ? (
            <div className="text-slate-500 text-xs text-center py-10">{err}</div>
          ) : (
            <>
            <div className="glass-panel-light rounded-xl p-4 mb-4">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  {(player?.league || player?.ranked_place) && (
                    <span className="flex items-center gap-1 text-[11px] font-display tracking-[0.25em] bg-white/5 border border-white/10 px-2 py-0.5 rounded text-slate-200">
                      {rankIconSrc(player?.league) ? (
                        <img src={rankIconSrc(player?.league)} alt="rank" className="w-10 h-10" />
                      ) : (
                        <Trophy size={11} className="neon-gold" />
                      )}
                      {player?.league === 'top500' && player?.ranked_place ? `TOP ${player.ranked_place}` : leagueText}
                    </span>
                  )}
                  <span className="font-mono text-2xl font-bold neon-gold">{ratingText}</span>
                </div>
              </div>
            </div>

            <div className="glass-panel-light rounded-xl p-4">
              <div className="flex items-center gap-2 mb-3">
                <Trophy size={14} className="neon-gold" />
                <h3 className="font-display text-xs font-bold tracking-[0.25em] uppercase">{t('profile.lifetimeStats')}</h3>
              </div>

              {stats ? (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                  <Stat label={t('common.rating')} value={ratingText} color="gold" />
                  <Stat label={t('stats.runs')} value={stats.total_runs} color="cyan" />
                  <Stat label={t('stats.wins')} value={stats.wins} color="lime" />
                  <Stat label={t('stats.losses')} value={stats.losses} color="coral" />
                  <Stat label={t('stats.winRate')} value={`${(stats.win_rate * 100).toFixed(1)}%`} color="gold" />
                  <Stat label={t('stats.campaign')} value={stats.campaign_wins} color="cyan" />
                  <Stat label={t('stats.battles')} value={stats.battle_wins} color="coral" />
                  <Stat label={t('stats.bestScore')} value={(typeof stats.best_score === 'number') ? stats.best_score.toLocaleString() : '—'} color="cyan" />
                  <div className="col-span-1">
                    <div className="text-[10px] uppercase text-slate-400 font-display mb-1">{t('stats.bestTime')}</div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-bold neon-gold">
                        {bestTimes.length > 0 ? `${bestTimes[0].time_seconds}s` : (stats.best_time ? `${stats.best_time}s` : '—')}
                      </span>
                      {bestTimes.length > 0 && (
                        <>
                          <span className="text-[10px] text-slate-500">
                            {bestTimes[0].mode === 'campaign' ? `Lvl ${bestTimes[0].level_id || '—'}` : 
                             bestTimes[0].mode?.startsWith('battle') ? 'Duel' : 
                             bestTimes[0].mode || '—'}
                          </span>
                          <button
                            onClick={() => setBestTimesExpanded(!bestTimesExpanded)}
                            className="text-slate-600 hover:text-slate-400 transition-colors"
                          >
                            <ChevronDown size={14} className={bestTimesExpanded ? 'rotate-180' : ''} />
                          </button>
                        </>
                      )}
                    </div>
                    {bestTimesExpanded && bestTimes.length > 0 && (
                      <div className="mt-2 space-y-1 max-h-32 overflow-auto">
                        {bestTimes.map((run, idx) => (
                          <div key={idx} className="text-[10px] text-slate-400 flex items-center gap-2">
                            <span className="font-mono neon-gold">{run.time_seconds}s</span>
                            <span className="text-slate-500">
                              {run.mode === 'campaign' ? `Lvl ${run.level_id || '—'}` : 
                               run.mode?.startsWith('battle') ? 'Duel' : 
                               run.mode || '—'}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="text-slate-500 text-xs text-center py-6">
                  <Clock size={16} className="mx-auto mb-2 opacity-60" />
                  {t('leaderboard.noRecords')}
                </div>
              )}
            </div>

            <div className="glass-panel-light rounded-xl p-5 mt-4">
              <div className="flex items-center gap-2 mb-3">
                <Trophy size={14} className="neon-gold" />
                <h3 className="font-display text-xs font-bold tracking-[0.25em] uppercase">{t('achievements.title')}</h3>
                <div className="ml-auto text-[11px] font-mono text-slate-400">
                  <AchievementCount status={achStatus} defs={achievementState.defs} state={achievementState.state} />
                </div>
              </div>

              <AchievementCatalog compact status={achStatus} defs={achievementState.defs} state={achievementState.state}
                onRetry={() => setAchievementRetry(v => v + 1)} />
            </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function Stat({ label, value, color }) {
  const c = { cyan: 'neon-cyan', coral: 'neon-coral', gold: 'neon-gold', lime: 'neon-lime' }[color];
  return (
    <div className="glass-panel rounded-lg p-3">
      <div className="text-[9px] tracking-[0.25em] uppercase text-slate-400 font-display">{label}</div>
      <div className={`font-mono font-bold text-xl ${c} mt-0.5`}>{value}</div>
    </div>
  );
}
