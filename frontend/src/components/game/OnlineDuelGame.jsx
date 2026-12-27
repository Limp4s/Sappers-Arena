import React, { useEffect, useMemo, useRef, useState, useCallback } from 'react';
import { ArrowLeft, ShieldAlert, Swords } from 'lucide-react';
import { Cell, StatsBar, GameOverModal } from './GameParts';
import { t, useLang } from '../../lib/i18n';
import { connectLobbyWs } from '../../lib/lobby_ws';
import { settleServerGame } from '../../lib/server_game';
import { loadEquipped, MINE_ICONS, CELL_THEMES, FX_EFFECTS, FLAG_SKINS } from '../../lib/shop';
import { sfx } from '../../lib/sounds';
import { ExplosionFlash } from '../ui/SkinVisuals';
import AchievementBanner from '../ui/AchievementBanner';

const makeEmptyBoard = (rows, cols) => Array.from({ length: rows }, () => Array.from({ length: cols }, () => ({
  revealed: false,
  flagged: false,
  mine: false,
  exploded: false,
  adjacent: 0,
})));

const applyChanges = (board, changes) => {
  if (!Array.isArray(changes) || changes.length === 0) return board;
  const next = board.map(row => [...row]);
  for (const ch of changes) {
    const r = ch?.r;
    const c = ch?.c;
    if (!Number.isInteger(r) || !Number.isInteger(c)) continue;
    if (!next[r] || !next[r][c]) continue;
    next[r][c] = {
      ...next[r][c],
      revealed: !!ch.revealed,
      flagged: !!ch.flagged,
      mine: !!ch.revealed && !!ch.mine,
      exploded: !!ch.exploded,
      adjacent: ch.revealed ? (ch.adjacent ?? 0) : 0,
    };
  }
  return next;
};

export default function OnlineDuelGame({ config, onCoinsEarned }) {
  const {
    rows, cols, mines, lives: livesTotal, mode, difficulty, label,
    onExit, player, lobbyCode, opponent,
  } = config;

  const playerName = player?.nick;
  const localTheme = loadEquipped(playerName);
  const [themes, setThemes] = useState({});

  const myTheme = themes?.[playerName] || localTheme;
  const oppName = opponent;
  const oppTheme = (oppName && themes?.[oppName]) ? themes[oppName] : null;

  const mineDef = MINE_ICONS[myTheme.mine] || MINE_ICONS.mine_default;
  const cellTheme = CELL_THEMES[myTheme.cell] || CELL_THEMES.cell_default;
  const fxDef = FX_EFFECTS[myTheme.fx] || FX_EFFECTS.fx_default;
  const flagDef = FLAG_SKINS[myTheme.flag] || FLAG_SKINS.flag_default;

  const oppMineDef = MINE_ICONS[oppTheme?.mine] || mineDef;
  const oppCellTheme = CELL_THEMES[oppTheme?.cell] || cellTheme;
  const oppFlagDef = FLAG_SKINS[oppTheme?.flag] || flagDef;

  const [myBoard, setMyBoard] = useState(() => makeEmptyBoard(rows, cols));
  const [oppBoard, setOppBoard] = useState(() => makeEmptyBoard(rows, cols));
  const [flagMode, setFlagMode] = useState(false);
  const [actualMines, setActualMines] = useState(mines);
  const [flagsDisabled, setFlagsDisabled] = useState(Boolean(config.no_flags));
  const [status, setStatus] = useState('idle'); // idle | playing | won | lost
  const [timer, setTimer] = useState(0);
  const [lives, setLives] = useState(livesTotal);
  const [oppLives, setOppLives] = useState(livesTotal);
  const [safe, setSafe] = useState(0);
  const [oppSafe, setOppSafe] = useState(0);
  const [totalSafe, setTotalSafe] = useState(rows * cols - mines);
  const [winner, setWinner] = useState(null);
  const [resultText, setResultText] = useState(null);
  const [wsError, setWsError] = useState(null);
  const [wsErrorDisplay, setWsErrorDisplay] = useState(null);
  const [connected, setConnected] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [resultId, setResultId] = useState(null);
  const [finalScore, setFinalScore] = useState(null);
  const [settlementError, setSettlementError] = useState(false);
  const settledIds = useRef(new Set());
  const settlingIds = useRef(new Set());
  const currentResultId = useRef(null);
  const [coinsAwarded, setCoinsAwarded] = useState(0);
  const [ratingDelta, setRatingDelta] = useState(0);
  const [rematchWaiting, setRematchWaiting] = useState(false);
  const [rematchVoted, setRematchVoted] = useState(false);
  const [oppRematchVoted, setOppRematchVoted] = useState(false);
  const [rematchSecondsLeft, setRematchSecondsLeft] = useState(0);
  const [rematchNotice, setRematchNotice] = useState(null);
  const [newUnlocked, setNewUnlocked] = useState([]);
  const [explosionFx, setExplosionFx] = useState(null);
  useEffect(() => {
    if (!explosionFx) return undefined;
    const timeout = setTimeout(() => setExplosionFx(null), 500);
    return () => clearTimeout(timeout);
  }, [explosionFx]);

  useLang();
  const timerRef = useRef(null);
  const wsRef = useRef(null);
  const roleRef = useRef(null);
  const opponentRef = useRef(opponent);
  const roundIdRef = useRef(null);
  const previousRounds = useRef(new Set());
  const finishedRef = useRef(false);
  const startedAtRef = useRef(null);
  const serverOffsetRef = useRef(0);
  const statusRef = useRef('idle');
  const livesRef = useRef(lives);
  const localThemeRef = useRef(localTheme);
  // A rematch vote belongs to one finished round, never another.
  const voteRef = useRef(null);
  const rematchTimeoutRef = useRef(null);
  const rematchTickRef = useRef(null);
  const pendingCancelRef = useRef(null);
  const mountedRef = useRef(true);
  livesRef.current = lives;
  localThemeRef.current = localTheme;

  const minesLeft = useMemo(() => Math.max(0, actualMines - myBoard.reduce((n, row) => n + row.filter(c => c.flagged).length, 0)), [actualMines, myBoard]);
  const gridStyle = useMemo(() => ({ display: 'grid', gridTemplateColumns: 'repeat(' + cols + ', minmax(0, 1fr))', gap: '3px' }), [cols]);

  const setStatusNow = useCallback(next => {
    statusRef.current = next;
    setStatus(next);
  }, []);

  const startTimer = useCallback(() => {
    if (timerRef.current) return;
    timerRef.current = setInterval(() => {
      const start = startedAtRef.current;
      if (start == null) return;
      const now = Math.floor(Date.now() / 1000) + serverOffsetRef.current;
      setTimer(Math.min(Math.max(0, now - start), 999));
    }, 250);
  }, []);
  const stopTimer = useCallback(() => {
    clearInterval(timerRef.current);
    timerRef.current = null;
  }, []);
  const syncClock = useCallback((msg, playing) => {
    const now = Number.isFinite(msg.server_now) ? msg.server_now : null;
    const start = Number.isFinite(msg.started_at) ? msg.started_at : null;
    if (now != null) serverOffsetRef.current = now - Math.floor(Date.now() / 1000);
    if (start != null) startedAtRef.current = start;
    if (playing && startedAtRef.current != null) {
      const current = now ?? (Math.floor(Date.now() / 1000) + serverOffsetRef.current);
      setTimer(Math.min(999, Math.max(0, current - startedAtRef.current)));
    }
  }, []);
  const clearVoteTimers = useCallback(() => {
    clearTimeout(rematchTimeoutRef.current);
    clearInterval(rematchTickRef.current);
    rematchTimeoutRef.current = null;
    rematchTickRef.current = null;
  }, []);
  const clearVote = useCallback((notice = null) => {
    clearVoteTimers();
    voteRef.current = null;
    setRematchWaiting(false);
    setRematchVoted(false);
    setOppRematchVoted(false);
    setRematchSecondsLeft(0);
    setRematchNotice(notice);
  }, [clearVoteTimers]);

  const sendRound = useCallback((type, extra = {}, round = roundIdRef.current) => {
    if (roleRef.current == null || wsRef.current?.ws?.readyState !== WebSocket.OPEN) return false;
    const message = { type, ...extra, ...(round ? { round_id: round } : {}) };
    return wsRef.current.send(message) === true;
  }, []);

  const cancelRematch = useCallback((timedOut = false) => {
    const vote = voteRef.current;
    if (!vote) return;
    // Ignore timeout from a previous accepted round. It must not leave the current game.
    if (vote.round !== roundIdRef.current || statusRef.current === 'playing') return;
    if (!sendRound('rematch_cancel', {}, vote.round)) pendingCancelRef.current = vote.round;
    clearVote(timedOut ? { key: 'game.rematchTimeout' } : null);
  }, [clearVote, sendRound]);

  const startVoteClock = useCallback((vote, seconds = 15) => {
    clearVoteTimers();
    const expires = Date.now() + Math.max(1, Math.min(15, Number(seconds) || 15)) * 1000;
    vote.expires = expires;
    setRematchSecondsLeft(Math.ceil((expires - Date.now()) / 1000));
    rematchTickRef.current = setInterval(() => {
      if (voteRef.current !== vote) return;
      setRematchSecondsLeft(Math.max(0, Math.ceil((expires - Date.now()) / 1000)));
    }, 250);
    rematchTimeoutRef.current = setTimeout(() => {
      if (voteRef.current === vote) cancelRematch(true);
    }, Math.max(0, expires - Date.now()));
  }, [cancelRematch, clearVoteTimers]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopTimer();
      clearVoteTimers();
      voteRef.current = null;
    };
  }, [stopTimer, clearVoteTimers]);

  useEffect(() => {
    if (!wsError) { setWsErrorDisplay(null); return; }
    const timer = setTimeout(() => setWsErrorDisplay(wsError), 5000);
    return () => clearTimeout(timer);
  }, [wsError]);

  const resetRound = useCallback((msg) => {
    // All previous result, cooldown and vote state is invalid at a round boundary.
    stopTimer(); clearVote(); pendingCancelRef.current = null;
    finishedRef.current = false;
    currentResultId.current = null;
    setResultId(null); setFinalScore(null); setSettlementError(false);
    setWinner(null); setResultText(null); setModalOpen(false); setSubmitted(false);
    setCoinsAwarded(0); setRatingDelta(0); setFlagMode(false); setExplosionFx(null);
    const count = msg.config?.mines ?? mines;
    setActualMines(count); setTotalSafe(rows * cols - count);
    setFlagsDisabled(Boolean(msg.config?.no_flags ?? config.no_flags));
    setLives(Number.isFinite(msg.your_lives) ? msg.your_lives : livesTotal);
    setOppLives(Number.isFinite(msg.opp_lives) ? msg.opp_lives : livesTotal);
    setSafe(Number.isFinite(msg.your_safe) ? msg.your_safe : 0);
    setOppSafe(Number.isFinite(msg.opp_safe) ? msg.opp_safe : 0);
    setMyBoard(applyChanges(makeEmptyBoard(rows, cols), msg.your_cells));
    setOppBoard(applyChanges(makeEmptyBoard(rows, cols), msg.opp_cells));
    setTimer(0);
    startedAtRef.current = null;
    syncClock(msg, true);
    setStatusNow('playing');
    startTimer();
  }, [rows, cols, mines, livesTotal, config.no_flags, clearVote, stopTimer, startTimer, setStatusNow, syncClock]);

  useEffect(() => {
    if (!lobbyCode || !playerName) return;
    // An old socket can emit a delayed close/error after a reconnect. Only the
    // current connection generation may change state or schedule another socket.
    let alive = true;
    let generation = 0;
    let ping = null;
    let reconnect = null;
    let attempt = 0;
    const clearPing = () => { clearInterval(ping); ping = null; };
    const stopReconnect = () => { clearTimeout(reconnect); reconnect = null; };
    const scheduleReconnect = () => {
      if (!alive || reconnect != null) return;
      const delay = Math.min(15000, 600 + attempt * 900);
      reconnect = setTimeout(() => { reconnect = null; attempt += 1; connect(); }, delay);
    };
    const setRound = id => {
      if (!id || id === roundIdRef.current) return;
      if (roundIdRef.current) previousRounds.current.add(roundIdRef.current);
      roundIdRef.current = id;
    };
    const votesFrom = (msg) => {
      if (!Array.isArray(msg.votes)) return;
      const own = msg.votes.includes(playerName);
      const other = msg.votes.some(nick => nick !== playerName);
      setRematchWaiting(own || other);
      setOppRematchVoted(other);
      if (own) {
        setRematchVoted(true);
        if (!voteRef.current) {
          const vote = { round: roundIdRef.current, queued: false };
          voteRef.current = vote;
          startVoteClock(vote, msg.expires_in || 15);
        }
      } else {
        clearVoteTimers();
        voteRef.current = null;
        setRematchVoted(false); setRematchSecondsLeft(0);
      }
    };
    const handleResult = msg => {
      const id = msg.game_id || msg.game_ids?.[playerName];
      // Legacy servers may omit round IDs; a previously settled result still
      // cannot re-open the old result dialog after an accepted rematch.
      if (id && settledIds.current.has(id) && currentResultId.current !== id) return;
      const iWon = msg.winner === playerName;
      finishedRef.current = true;
      setWinner(msg.winner); setResultText(iWon ? t('game.youWon') : t('game.youLost'));
      setStatusNow(iWon ? 'won' : 'lost'); stopTimer();
      const details = msg.results?.[playerName];
      if (details) {
        if (Number.isFinite(details.score)) setFinalScore(details.score);
        if (Number.isFinite(details.time_seconds)) setTimer(details.time_seconds);
        if (Number.isFinite(details.lives_remaining)) setLives(details.lives_remaining);
        if (Number.isFinite(details.safe_revealed)) setSafe(details.safe_revealed);
      }
      if (id) {
        currentResultId.current = id;
        setResultId(id);
      } else setSettlementError(true);
    };
    const onMessage = msg => {
      if (!msg || typeof msg !== 'object') return;
      if (!['init','rematch_start'].includes(msg.type) && msg.round_id && roundIdRef.current && msg.round_id !== roundIdRef.current) return;

      if (msg.type === 'themes' && msg.themes && typeof msg.themes === 'object') setThemes(msg.themes);
      if (msg.type === 'init') {
        setWsError(null); roleRef.current = msg.role; opponentRef.current = msg.opponent || opponent; setConnected(true);
        const oldRound = roundIdRef.current;
        const newRound = Boolean(msg.round_id && msg.round_id !== oldRound);
        const changedStart = Number.isFinite(msg.started_at) && startedAtRef.current != null && msg.started_at !== startedAtRef.current;
        setRound(msg.round_id);
        if (msg.themes && typeof msg.themes === 'object') setThemes(msg.themes);
        if (msg.status === 'playing') {
          if (newRound || changedStart || statusRef.current !== 'playing') resetRound(msg);
          else {
            // Reconnection in the same round: replace the complete visible snapshot.
            if (Array.isArray(msg.your_cells)) setMyBoard(applyChanges(makeEmptyBoard(rows,cols),msg.your_cells));
            if (Array.isArray(msg.opp_cells)) setOppBoard(applyChanges(makeEmptyBoard(rows,cols),msg.opp_cells));
            if (Number.isFinite(msg.your_lives)) setLives(msg.your_lives);
            if (Number.isFinite(msg.opp_lives)) setOppLives(msg.opp_lives);
            if (Number.isFinite(msg.your_safe)) setSafe(msg.your_safe);
            if (Number.isFinite(msg.opp_safe)) setOppSafe(msg.opp_safe);
            const count = msg.config?.mines ?? mines;
            setActualMines(count); setTotalSafe(rows*cols-count);
            setFlagsDisabled(Boolean(msg.config?.no_flags ?? config.no_flags));
            syncClock(msg,true); startTimer();
          }
        } else {
          stopTimer();
          if (newRound) { resetRound(msg); stopTimer(); setStatusNow('idle'); }
          if (Array.isArray(msg.your_cells)) setMyBoard(applyChanges(makeEmptyBoard(rows,cols),msg.your_cells));
          if (Array.isArray(msg.opp_cells)) setOppBoard(applyChanges(makeEmptyBoard(rows,cols),msg.opp_cells));
          if (Number.isFinite(msg.your_lives)) setLives(msg.your_lives);
          if (Number.isFinite(msg.opp_lives)) setOppLives(msg.opp_lives);
          if (Number.isFinite(msg.your_safe)) setSafe(msg.your_safe);
          if (Number.isFinite(msg.opp_safe)) setOppSafe(msg.opp_safe);
          if (msg.game_id || msg.game_ids?.[playerName]) handleResult(msg);
          if (pendingCancelRef.current && pendingCancelRef.current === roundIdRef.current) {
            sendRound('rematch_cancel', {}, pendingCancelRef.current);
            pendingCancelRef.current = null;
          }
          // Send queued votes only after authenticated init confirms this exact finished round.
          const vote = voteRef.current;
          if (vote?.queued && vote.round === roundIdRef.current && vote.expires > Date.now() && msg.status === 'finished') {
            if (sendRound('rematch', {}, vote.round)) vote.queued = false;
          } else if (Array.isArray(msg.rematch_votes)) votesFrom({ votes:msg.rematch_votes, expires_in:msg.expires_in });
        }
        return;
      }

      if (msg.type === 'player_update') {
        if (currentResultId.current || (msg.player !== playerName && msg.player !== opponentRef.current)) return;
        if (msg.player === playerName) {
          try {
            const changes = Array.isArray(msg.changes) ? msg.changes : [];
            const exploded = changes.find(ch => ch?.revealed && ch.mine && ch.exploded);
            if (exploded) {
              const target = document.querySelector('[data-testid="grid-cell-' + exploded.r + '-' + exploded.c + '"]');
              const rect = target?.getBoundingClientRect();
              setExplosionFx({ x:rect ? rect.left+rect.width/2 : window.innerWidth/2, y:rect ? rect.top+rect.height/2 : window.innerHeight/2, id:Date.now() });
              sfx.explosion();
              if (Number.isFinite(msg.lives) && msg.lives < livesRef.current) sfx.lifeLost();
            } else if (changes.some(ch => ch?.flagged === true)) sfx.flag();
            else if (changes.some(ch => ch?.revealed && !ch.mine)) sfx.reveal();
            else if (changes.some(ch => ch?.flagged === false)) sfx.unflag();
          } catch {}
          setMyBoard(b => applyChanges(b,msg.changes));
          if (Number.isFinite(msg.lives)) setLives(msg.lives);
          if (Number.isFinite(msg.safe)) setSafe(msg.safe);
          if (Number.isFinite(msg.total_safe)) setTotalSafe(msg.total_safe);
          if (msg.done && !finishedRef.current) {
            finishedRef.current = true; setStatusNow(msg.won ? 'won' : 'lost'); stopTimer();
          }
        } else {
          setOppBoard(b => applyChanges(b,msg.changes));
          if (Number.isFinite(msg.lives)) setOppLives(msg.lives);
          if (Number.isFinite(msg.safe)) setOppSafe(msg.safe);
        }
        return;
      }
      if (msg.type === 'duel_over') { handleResult(msg); return; }

      if (msg.type === 'rematch_wait') {
        if (statusRef.current === 'playing') return;
        setRematchWaiting(true);
        if (Array.isArray(msg.votes)) votesFrom(msg);
        else if (msg.who && msg.who !== playerName) setOppRematchVoted(true);
        setRematchNotice(null);
        return;
      }
      if (msg.type === 'rematch_cancelled') {
        if (Array.isArray(msg.votes)) votesFrom(msg); else clearVote();
        if (msg.reason === 'timeout' || msg.reason === 'expired') setRematchNotice({key:'game.rematchTimeout'});
        else if (msg.who !== playerName) setRematchNotice({key:'game.rematchCancelled'});
        return;
      }
      if (msg.type === 'rematch_rejected') {
        clearVote(msg.reason === 'ranked_cooldown'
          ? { key:'game.rematchRankedCooldown', seconds:Math.max(0, Number(msg.retry_after)||0) }
          : { key:'game.rematchRejected' });
        return;
      }
      if (msg.type === 'rematch_start') {
        if (msg.previous_round_id && roundIdRef.current && msg.previous_round_id !== roundIdRef.current) return;
        if (msg.round_id && (msg.round_id === roundIdRef.current || previousRounds.current.has(msg.round_id))) return;
        setRound(msg.round_id);
        resetRound(msg);
        return;
      }
      if (msg.type === 'error') {
        if (voteRef.current) clearVote({key:'game.rematchRejected'});
        else setWsError(msg.error || 'Error');
      }
    };

    function connect() {
      if (!alive) return;
      const id = ++generation;
      const active = () => alive && id === generation;
      const old = wsRef.current;
      wsRef.current = null; roleRef.current = null; setConnected(false);
      old?.close?.();
      clearPing(); stopReconnect();
      setWsError(null);
      const conn = connectLobbyWs(lobbyCode, {
        onOpen: () => {
          if (!active()) return;
          attempt = 0; stopReconnect(); clearPing();
          setWsError(null);
          ping = setInterval(() => { if (active()) conn.send({type:'ping'}); },20000);
          conn.send({type:'theme',theme:localThemeRef.current});
        },
        onMessage: msg => { if (active()) onMessage(msg); },
        onError: () => { if (active()) setWsError('WebSocket error.'); },
        onClose: event => {
          if (!active()) return;
          clearPing(); roleRef.current = null; setConnected(false);
          setWsError('Disconnected.' + (Number.isFinite(event?.code) ? ' (' + event.code + ')' : ''));
          scheduleReconnect();
        },
      });
      wsRef.current = conn;
    }
    connect();
    return () => {
      alive=false; generation += 1; stopReconnect(); clearPing();
      roleRef.current=null;
      wsRef.current?.close?.(); wsRef.current=null;
    };
  }, [lobbyCode, playerName, rows, cols, mines, livesTotal, opponent, config.no_flags, resetRound, clearVote, clearVoteTimers, startVoteClock, sendRound, stopTimer, startTimer, syncClock, setStatusNow]);

  const revealCell = (r,c) => {
    if (statusRef.current !== 'playing' || finishedRef.current) return;
    if (sendRound('open',{r,c})) try { sfx.click(); } catch {}
  };
  const flagCell = (r,c) => {
    if (flagsDisabled || statusRef.current !== 'playing' || finishedRef.current) return;
    if (sendRound('flag',{r,c})) try { sfx.click(); } catch {}
  };
  const chordCell = (r,c) => {
    if (statusRef.current === 'playing' && !finishedRef.current) sendRound('chord',{r,c});
  };

  const doSubmit = useCallback(async () => {
    const id = resultId;
    if (!playerName || !id || settledIds.current.has(id) || settlingIds.current.has(id)) return;
    settlingIds.current.add(id); setSettlementError(false);
    try {
      const res = await settleServerGame(id);
      settledIds.current.add(id);
      if (!mountedRef.current || currentResultId.current !== id) return;
      const awarded = res.coins_awarded ?? 0;
      setCoinsAwarded(awarded); setRatingDelta(res.rating_delta ?? 0);
      if (Number.isFinite(res.entry?.score)) setFinalScore(res.entry.score);
      if (Array.isArray(res?.new_unlocked)) setNewUnlocked(res.new_unlocked);
      onCoinsEarned?.(awarded); setSubmitted(true); setModalOpen(true);
    } catch {
      if (mountedRef.current && currentResultId.current === id) setSettlementError(true);
    } finally { settlingIds.current.delete(id); }
  }, [playerName,resultId,onCoinsEarned]);

  useEffect(() => { if (resultId) void doSubmit(); }, [resultId,doSubmit]);

  const requestRematch = () => {
    if (voteRef.current || statusRef.current === 'playing' || !currentResultId.current) return;
    const vote = { round:roundIdRef.current, queued:false };
    voteRef.current=vote; pendingCancelRef.current=null;
    setRematchWaiting(true); setRematchVoted(true); setRematchNotice(null);
    startVoteClock(vote,15);
    if (!sendRound('rematch',{},vote.round)) {
      vote.queued=true;
      setRematchNotice({key:'game.rematchReconnecting'});
    }
  };

  const leaveGame = () => {
    if (voteRef.current) cancelRematch(false);
    onExit?.();
  };

  return (
    <div className="min-h-screen w-full relative flex flex-col" data-testid="online-duel-screen" onContextMenu={(e) => e.preventDefault()}>
      <ExplosionFlash effect={fxDef} point={explosionFx} />
      <AchievementBanner
        items={newUnlocked}
        onDone={() => setNewUnlocked([])}
        textForId={(id) => t(`achievements.items.${id}.title`)}
      />
      <header className="relative z-10 max-w-[1600px] mx-auto w-full px-4 md:px-6 pt-5 pb-3">
        <div className="flex items-center justify-between gap-4 flex-wrap">
          <button onClick={leaveGame} className="neon-btn flex items-center gap-2" data-testid="exit-online-btn">
            <ArrowLeft size={14} /> {t('common.exit')}
          </button>
          <div className="flex items-center gap-3">
            <ShieldAlert size={22} className="neon-cyan" />
            <div>
              <div className="font-display text-xl font-black tracking-tight neon-cyan leading-none">
                {label || 'ONLINE'}
              </div>
              <div className="text-[9px] tracking-[0.3em] uppercase text-slate-500 font-display mt-1">
                {mode.toUpperCase()} · {rows}×{cols} · {actualMines} {t('game.minesLower')} · {livesTotal} {t('game.livesLower')}
                {opponent && <> · {t('common.vs')} <span className="neon-coral">{opponent}</span></>}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {opponent && <div className="pill flex items-center gap-1 text-[10px]"><Swords size={11} /> {opponent}</div>}
          </div>
        </div>
      </header>

      <main className="relative z-10 flex-1 max-w-[1600px] mx-auto w-full px-4 md:px-6 pb-8 flex flex-col gap-4">
        <StatsBar timer={timer} lives={lives} livesTotal={livesTotal} score={safe} minesLeft={minesLeft} flagMode={flagMode} onToggleFlagMode={flagsDisabled ? undefined : () => setFlagMode(v => !v)} onReset={() => {}} infiniteLives={false} showReset={false} />

        {settlementError && <div role="alert" className="glass-panel rounded-lg p-3 flex items-center justify-between">
          <span>{t('common.failed')}</span>
          {resultId && <button className="neon-btn" onClick={doSubmit}>{t('common.continue')}</button>}
        </div>}
        {wsErrorDisplay && (
          <div className="glass-panel rounded-xl px-5 py-4 border border-[#FF2A6D]/40" data-testid="ws-error">
            <div className="font-mono text-[12px] neon-coral">{wsErrorDisplay}</div>
          </div>
        )}

        {winner && (
          <div className={`glass-panel rounded-xl px-5 py-4 flex items-center justify-between gap-4 border ${winner === playerName ? 'border-[#00FF9D]/50' : 'border-[#FF2A6D]/50'}`}>
            <div>
              <div className={`font-display text-xl font-black tracking-tight ${winner === playerName ? 'neon-lime' : 'neon-coral'}`}>
                {resultText || (winner === playerName ? t('game.victory') : t('game.defeat'))}
              </div>
              <div className="text-[10px] tracking-[0.25em] uppercase text-slate-500 font-display mt-1">
                {t('common.winner')}: <span className="text-white shadow-[0_0_10px_rgba(255,255,255,0.55)]">{winner}</span>
              </div>
            </div>
            <div className="text-right">
              <div className="font-mono text-2xl font-black text-white shadow-[0_0_10px_rgba(255,255,255,0.55)]">{String(timer).padStart(3, '0')}s</div>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 flex-1">
          <div className="glass-panel game-board-panel rounded-xl p-4 md:p-6 flex items-center justify-center relative overflow-hidden" style={{ borderColor: '#00FF9D38' }}>
            <div className="w-full" style={{ maxWidth: `min(100%, ${cols * 48}px)` }}>
              <div className="flex items-center justify-between gap-3 mb-3">
                <div className="text-[10px] tracking-[0.25em] uppercase text-slate-400 font-display">
                  {t(mode.startsWith('battle_') ? 'battles.you' : 'common.you')} · {safe}/{totalSafe} · {t('game.lives')} {lives}
                </div>
                <div className="pill border border-[#00FF9D]/40 text-[10px] font-display neon-lime px-3 py-1">
                  {playerName || t('common.you')}
                </div>
              </div>
              <div style={gridStyle}>
                {myBoard.map((row, r) => row.map((cell, c) => (
                  <Cell key={`m-${r}-${c}`} cell={cell} r={r} c={c} onReveal={revealCell} onFlag={flagCell} onChord={chordCell} flagDisabled={flagsDisabled}
                    disabled={!connected || status !== 'playing'} revealDelay={0} mineSkin={mineDef.id} cellTheme={cellTheme} flagColor={flagDef.color} flagSkin={flagDef.id} flagMode={flagMode} />
                )))}
              </div>
            </div>
          </div>

          <div className="glass-panel game-board-panel rounded-xl p-4 md:p-6 flex items-center justify-center relative overflow-hidden" style={{ borderColor: '#FF2A6D38' }}>
            <div className="w-full" style={{ maxWidth: `min(100%, ${cols * 48}px)` }}>
              <div className="flex items-center justify-between gap-3 mb-3">
                <div className="text-[10px] tracking-[0.25em] uppercase text-slate-400 font-display">
                  {t(mode.startsWith('battle_') ? 'battles.publicOpponent' : 'common.opponent')} · {oppSafe}/{totalSafe} · {t('game.lives')} {oppLives}
                </div>
                <div className="pill border border-[#FF2A6D]/40 text-[10px] font-display neon-coral px-3 py-1">
                  {opponent || t('common.opponent')}
                </div>
              </div>
              <div style={gridStyle}>
                {oppBoard.map((row, r) => row.map((cell, c) => (
                  <Cell key={`o-${r}-${c}`} cell={cell} r={r} c={c} onReveal={() => {}} onFlag={() => {}}
                    disabled={true} revealDelay={0} mineSkin={oppMineDef.id} cellTheme={oppCellTheme} flagColor={oppFlagDef.color} flagSkin={oppFlagDef.id} />
                )))}
              </div>
            </div>
          </div>
        </div>

      </main>

      <GameOverModal open={modalOpen} won={status === 'won'} score={finalScore ?? safe} time={timer}
        livesRemaining={lives} livesTotal={livesTotal} difficulty={difficulty}
        playerName={playerName} onSubmit={doSubmit} flags={0}
        onClose={() => setModalOpen(false)} onNewGame={requestRematch} onExit={leaveGame}
        submitted={submitted} coinsAwarded={coinsAwarded} ratingDelta={ratingDelta}
        rematchWaiting={rematchWaiting} rematchVoted={rematchVoted} oppRematchVoted={oppRematchVoted} rematchSecondsLeft={rematchSecondsLeft} rematchNotice={rematchNotice ? t(rematchNotice.key,{seconds:rematchNotice.seconds ?? 0}) : null} onCancelRematch={() => cancelRematch(false)}
        noSubmit={false} mode={mode} lobbyResult={null} opponent={opponent} levelId={null}
      />
    </div>
  );
}
