import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { ArrowLeft, ShieldAlert, Infinity as InfinityIcon, Swords } from 'lucide-react';
import { createEmptyBoard, placeMines, floodReveal, calculateScore } from '../../lib/game';
import { createServerGame, serverGameAction, settleServerGame, boardFromSnapshot } from '../../lib/server_game';
import { sfx } from '../../lib/sounds';
import { Cell, StatsBar, GameOverModal } from './GameParts';
import { computeStars, recordLevelResult, saveProgress, syncCampaignProgress } from '../../lib/levels';
import { isOfflineMode } from '../../lib/player';
import { MINE_ICONS, CELL_THEMES, FX_EFFECTS, FLAG_SKINS, loadEquipped, getAccent } from '../../lib/shop';
import { createSeededRandom } from '../../lib/lobby';
import { t, useLang } from '../../lib/i18n';
import { ExplosionFlash } from '../ui/SkinVisuals';
import AchievementBanner from '../ui/AchievementBanner';

export default function MinesweeperGame({ config, onCoinsEarned }) {
  const { rows, cols, mines, lives: livesTotal, mode, difficulty, levelId, label,
    onExit, player, infiniteLives, seed, opponent, onTutorialDone } = config;
  const playerName = player?.nick;
  // Offline play and admin infinity are practice, never online score submissions.
  const offline = isOfflineMode();
  const practice = offline || Boolean(infiniteLives);
  const tutorialEnabled = mode === 'campaign' && Number(levelId) === 1 && (config.tutorial ?? true);
  const [tutorialStep, setTutorialStep] = useState(tutorialEnabled ? 0 : null);
  const tutorialNotified = useRef(false);
  const [board, setBoard] = useState(() => createEmptyBoard(rows, cols));
  const [lives, setLives] = useState(livesTotal);
  const [actualMines, setActualMines] = useState(mines);
  const [flagsCount, setFlagsCount] = useState(0);
  const [safeRevealed, setSafeRevealed] = useState(0);
  const [status, setStatus] = useState('idle');
  const [timer, setTimer] = useState(0);
  const [score, setScore] = useState(0);
  const [modalOpen, setModalOpen] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [coinsAwarded, setCoinsAwarded] = useState(0);
  const [ratingDelta, setRatingDelta] = useState(0);
  const [newUnlocked, setNewUnlocked] = useState([]);
  const [flagMode, setFlagMode] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [explosionFx, setExplosionFx] = useState(null);
  const [shaking, setShaking] = useState(false);
  const gameId = useRef(null);
  const active = useRef(true);
  const generation = useRef(0);
  const actionBusy = useRef(false);
  const settling = useRef(false);
  const minesPlaced = useRef(false);
  const effectTimer = useRef(null);
  const startTime = useRef(null);
  const pendingAction = useRef(null);
  useLang();

  const theme = useMemo(() => loadEquipped(playerName), [playerName]);
  const mineDef = MINE_ICONS[theme.mine] || MINE_ICONS.mine_default;
  const cellTheme = CELL_THEMES[theme.cell] || CELL_THEMES.cell_default;
  const fxDef = FX_EFFECTS[theme.fx] || FX_EFFECTS.fx_default;
  const flagDef = FLAG_SKINS[theme.flag] || FLAG_SKINS.flag_default;

  useEffect(() => {
    active.current = true;
    return () => { active.current = false; generation.current += 1; clearTimeout(effectTimer.current); };
  }, []);
  useEffect(() => {
    if (status !== 'playing') return;
    if (startTime.current === null) startTime.current = Date.now() - timer * 1000;
    const id = setInterval(() => setTimer(Math.min(999, Math.floor((Date.now() - startTime.current) / 1000))), 1000);
    return () => clearInterval(id);
  }, [status]); // eslint-disable-line react-hooks/exhaustive-deps

  const notifyTutorial = useCallback(() => {
    if (tutorialNotified.current || !tutorialEnabled) return;
    tutorialNotified.current = true;
    onTutorialDone?.();
  }, [tutorialEnabled, onTutorialDone]);

  const explode = useCallback((r, c) => {
    sfx.explosion();
    const rect = document.querySelector('[data-testid="grid-cell-' + r + '-' + c + '"]')?.getBoundingClientRect();
    setExplosionFx(rect ? { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2, id: Date.now() } : null);
    setShaking(true);
    clearTimeout(effectTimer.current);
    effectTimer.current = setTimeout(() => { setExplosionFx(null); setShaking(false); }, 620);
  }, []);

  const reset = useCallback(() => {
    generation.current += 1;
    gameId.current = null; actionBusy.current = false; settling.current = false; minesPlaced.current = false;
    startTime.current = null; pendingAction.current = null;
    clearTimeout(effectTimer.current);
    setBoard(createEmptyBoard(rows, cols)); setLives(livesTotal); setActualMines(mines); setFlagsCount(0); setSafeRevealed(0);
    setStatus('idle'); setTimer(0); setScore(0); setModalOpen(false); setSubmitted(false);
    setCoinsAwarded(0); setRatingDelta(0); setFlagMode(false); setBusy(false); setError(null);
    setShaking(false); setExplosionFx(null);
    setTutorialStep(tutorialEnabled && !tutorialNotified.current ? 0 : null);
  }, [rows, cols, mines, livesTotal, tutorialEnabled]);

  // A single, idempotent server settlement is the only route to progress, score and awards.
  const settle = useCallback(async (id, won, round) => {
    if (!id || settling.current) return;
    settling.current = true;
    setError(null);
    setBusy(true);
    try {
      const result = await settleServerGame(id);
      if (!active.current || generation.current !== round) return;
      if (mode === 'campaign') {
        if (result.progress && typeof result.progress === 'object') saveProgress(result.progress);
        else await syncCampaignProgress();
      }
      if (!active.current || generation.current !== round) return;
      setCoinsAwarded(result.coins_awarded ?? 0);
      setRatingDelta(result.rating_delta ?? 0);
      setNewUnlocked(Array.isArray(result.new_unlocked) ? result.new_unlocked : []);
      setSubmitted(true);
      onCoinsEarned?.(result.coins_awarded ?? 0);
      if (won) notifyTutorial();
      setModalOpen(true);
    } catch (e) {
      if (active.current && generation.current === round) setError({ kind: 'settle', message: e.response?.data?.detail || t('common.failed') });
    } finally {
      if (active.current && generation.current === round) {
        setBusy(false); settling.current = false;
      }
    }
  }, [mode, notifyTutorial, onCoinsEarned]);

  const finishPractice = useCallback((won, next, safe, remaining) => {
    setStatus(won ? 'won' : 'lost');
    const finalScore = calculateScore({ difficulty, safeRevealed: safe, timeSeconds: timer, livesRemaining: remaining, won });
    setScore(finalScore);
    setBoard(next.map(row => row.map(cell => cell.mine ? { ...cell, revealed: true } : cell)));
    if (won) { sfx.victory(); notifyTutorial(); } else sfx.gameOver();
    if (offline && mode === 'campaign' && levelId != null) {
      recordLevelResult(levelId, { stars: won ? computeStars(remaining, livesTotal) : 0, score: won ? finalScore : 0, time: timer, won });
    }
    setModalOpen(true);
  }, [difficulty, timer, offline, mode, levelId, livesTotal, notifyTutorial]);

  const applySnapshot = (snapshot, action, r, c, round) => {
    if (!active.current || generation.current !== round) return;
    const next = boardFromSnapshot(snapshot, board);
    setBoard(next);
    setActualMines(Number(snapshot.mines));
    setLives(Number(snapshot.lives)); setFlagsCount(Number(snapshot.flags));
    setSafeRevealed(Number(snapshot.safe_revealed)); setScore(Number(snapshot.score ?? 0));
    setTimer(Number(snapshot.time_seconds ?? 0));
    if (snapshot.started && startTime.current === null) startTime.current = Date.now() - Number(snapshot.time_seconds || 0) * 1000;
    if (action === 'open' && next[r]?.[c]?.exploded && !board[r]?.[c]?.exploded) explode(r, c);
    else if (action === 'flag') (next[r]?.[c]?.flagged ? sfx.flag : sfx.unflag)();
    else if (action === 'open') sfx.reveal();
    if (action === 'open' && tutorialStep === 0 && snapshot.started) setTutorialStep(1);
    if (snapshot.done) {
      setStatus(snapshot.won ? 'won' : 'lost');
      setTutorialStep(null);
      if (snapshot.won) sfx.victory(); else sfx.gameOver();
      void settle(snapshot.game_id || gameId.current, snapshot.won, round);
    } else setStatus(snapshot.started ? 'playing' : 'idle');
  };

  const requestAction = async (action, r, c) => {
    if (actionBusy.current || settling.current || status === 'won' || status === 'lost') return;
    const round = generation.current;
    actionBusy.current = true;
    setBusy(true); setError(null);
    pendingAction.current = { action, r, c };
    try {
      if (!gameId.current) {
        const created = await createServerGame(config);
        if (!active.current || generation.current !== round) return;
        gameId.current = created.game_id;
        if (!gameId.current) throw new Error('Missing game ID');
      }
      const updated = await serverGameAction(gameId.current, action, r, c);
      if (!active.current || generation.current !== round) return;
      pendingAction.current = null;
      applySnapshot(updated, action, r, c, round);
    } catch (e) {
      if (active.current && generation.current === round) {
        // Never silently switch a failed authenticated request to an offline result.
        setError({ kind: 'action', message: e.response?.data?.detail || t('common.failed') });
      }
    } finally {
      if (active.current && generation.current === round) {
        actionBusy.current = false;
        if (!settling.current) setBusy(false);
      }
    }
  };

  const playLocal = (action, r, c) => {
    if (status === 'won' || status === 'lost') return;
    const cell = board[r][c];
    if (cell.revealed) return;
    let next = board.map(row => row.map(cl => ({ ...cl })));
    if (action === 'flag') {
      next[r][c].flagged = !cell.flagged;
      setFlagsCount(f => f + (next[r][c].flagged ? 1 : -1));
      (next[r][c].flagged ? sfx.flag : sfx.unflag)();
      setBoard(next);
      return;
    }
    if (cell.flagged) return;
    if (!minesPlaced.current) {
      next = placeMines(next, mines, r, c, seed == null ? Math.random : createSeededRandom(seed));
      minesPlaced.current = true;
      startTime.current = Date.now();
      setStatus('playing');
    }
    if (tutorialStep === 0) setTutorialStep(1);
    if (next[r][c].mine) {
      next[r][c].revealed = true; next[r][c].exploded = true;
      const newLives = infiniteLives ? lives : lives - 1;
      setLives(newLives); explode(r, c);
      if (newLives <= 0) { finishPractice(false, next, safeRevealed, 0); return; }
      setBoard(next);
      return;
    }
    floodReveal(next, r, c);
    const safe = next.reduce((n, row) => n + row.filter(cl => cl.revealed && !cl.mine).length, 0);
    setSafeRevealed(safe); setBoard(next); sfx.reveal();
    setScore(calculateScore({ difficulty, safeRevealed: safe, timeSeconds: timer, livesRemaining: lives, won: false }));
    if (safe >= rows * cols - mines) finishPractice(true, next, safe, lives);
  };

  const revealCell = (r, c) => practice ? playLocal('open', r, c) : requestAction('open', r, c);
  const flagCell = (r, c) => {
    if (config.no_flags) return;
    if (practice) playLocal('flag', r, c); else void requestAction('flag', r, c);
  };
  const chordCell = (r, c) => {
    if (!practice) { void requestAction('chord', r, c); return; }
    if (status !== 'playing') return;
    const cell = board[r]?.[c];
    if (!cell?.revealed || cell.mine || !cell.adjacent) return;
    const neighbors = [];
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
      if ((dr || dc) && board[r+dr]?.[c+dc]) neighbors.push([r+dr, c+dc]);
    }
    if (neighbors.filter(([nr,nc]) => board[nr][nc].flagged).length !== cell.adjacent) return;
    const next = board.map(row => row.map(cl => ({...cl})));
    let remaining = lives;
    for (const [nr,nc] of neighbors) {
      if (next[nr][nc].revealed || next[nr][nc].flagged) continue;
      if (next[nr][nc].mine) {
        next[nr][nc].revealed = true; next[nr][nc].exploded = true;
        if (!infiniteLives) remaining--;
        explode(nr,nc); if (remaining <= 0) break;
      } else floodReveal(next,nr,nc);
    }
    const safe = next.reduce((n,row) => n + row.filter(cl => cl.revealed && !cl.mine).length,0);
    setLives(remaining); setBoard(next); setSafeRevealed(safe);
    if (remaining <= 0) finishPractice(false,next,safe,0);
    else if (safe >= rows * cols - mines) finishPractice(true,next,safe,remaining);
    else setScore(calculateScore({difficulty,safeRevealed:safe,timeSeconds:timer,livesRemaining:remaining,won:false}));
  };
  const retry = () => {
    if (error?.kind === 'settle') void settle(gameId.current, status === 'won', generation.current);
    else if (pendingAction.current) {
      const { action, r, c } = pendingAction.current;
      // Open is idempotent. A toggle flag may already have reached the server on timeout;
      // restart rather than accidentally toggling it twice.
      if (action === 'flag') reset(); else void requestAction(action, r, c);
    } else reset();
  };

  const displayLives = infiniteLives ? 99 : livesTotal;
  const tutorialMessages = [t('tutorial.step0'), t('tutorial.step2'), t('tutorial.step4b'), t('onboarding.livesBody')];

  return (
    <div className="min-h-screen w-full relative flex flex-col" style={{ minHeight: '100dvh' }} data-testid="game-screen" onContextMenu={e => e.preventDefault()}>
      <AchievementBanner items={newUnlocked} onDone={() => setNewUnlocked([])} textForId={id => t('achievements.items.' + id + '.title')} />
      <ExplosionFlash effect={fxDef} point={explosionFx} />
      <header className="relative z-10 max-w-[1600px] mx-auto w-full px-4 md:px-6 pt-5 pb-3">
        <div className="flex items-center justify-between gap-4 flex-wrap">
          <button onClick={onExit} className="neon-btn flex items-center gap-2" data-testid="exit-game-btn"><ArrowLeft size={14} /> {t('common.exit')}</button>
          <div className="flex items-center gap-3">
            <ShieldAlert size={22} className="neon-cyan" />
            <div>
              <div className="font-display text-xl font-black tracking-tight neon-cyan leading-none">{tutorialStep != null ? 'TUTORIAL' : (label || t('game.defaultLabel'))}</div>
              <div className="text-[9px] tracking-[0.3em] uppercase text-slate-500 font-display mt-1">
                {mode.toUpperCase()} · {rows}×{cols} · {actualMines} {t('game.minesLower')} · {infiniteLives ? '∞' : livesTotal} {t('game.livesLower')}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {opponent && <div className="pill flex items-center gap-1 text-[10px]"><Swords size={11} /> {opponent}</div>}
            {infiniteLives && <div className="pill pill-active flex items-center gap-1" data-testid="infinite-lives-badge"><InfinityIcon size={12} /> {t('common.admin')}</div>}
            {offline && <div className="pill">{t('game.practiceNoSubmit')}</div>}
          </div>
        </div>
      </header>
      <main className="relative z-10 flex-1 max-w-[1600px] mx-auto w-full px-4 md:px-6 pb-8 flex flex-col gap-4">
        <StatsBar timer={timer} lives={lives} livesTotal={displayLives} score={score} minesLeft={Math.max(0, actualMines - flagsCount)}
          onReset={reset} infiniteLives={infiniteLives} flagMode={flagMode} onToggleFlagMode={config.no_flags ? undefined : () => setFlagMode(v => !v)} />
        {tutorialStep != null && <section className="glass-panel rounded-xl px-5 py-4 flex flex-wrap items-center justify-between gap-3" data-testid="tutorial-bar">
          <div className="text-sm text-slate-200" aria-live="polite">{tutorialMessages[tutorialStep]}</div>
          <div className="flex gap-2">
            {tutorialStep > 0 && <button className="neon-btn" onClick={() => setTutorialStep(s => s >= 3 ? null : s + 1)}>{t('common.continue')}</button>}
            <button type="button" className="neon-btn" data-testid="tutorial-skip-btn" onClick={() => { setTutorialStep(null); notifyTutorial(); }}>{t('onboarding.skip')}</button>
          </div>
        </section>}
        {error && <div className="glass-panel border border-red-500/40 rounded-xl p-3 flex items-center justify-between gap-3" role="alert">
          <span>{typeof error.message === 'string' ? error.message : t('common.failed')}</span>
          <button className="neon-btn" onClick={retry}>{error.kind === 'action' && pendingAction.current?.action === 'flag' ? t('game.reset') : t('common.continue')}</button>
        </div>}
        {busy && status !== 'playing' && <div className="text-sm text-slate-400" role="status">{t('game.uploading')}</div>}
        <div className={'glass-panel game-board-panel rounded-xl p-4 md:p-6 flex-1 flex items-center justify-center relative overflow-hidden ' + (shaking ? 'shake' : '')} style={{ borderColor: getAccent(cellTheme.accent) + '24' }}>
          <div className="w-full" style={{ maxWidth: 'min(100%, ' + cols * 48 + 'px)' }} data-testid="game-grid">
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(' + cols + ', minmax(0, 1fr))', gap: '3px' }}>
              {board.map((row, r) => row.map((cell, c) => <Cell key={r + '-' + c} cell={cell} r={r} c={c}
                onReveal={revealCell} onFlag={flagCell} onChord={chordCell} flagDisabled={config.no_flags} disabled={busy || Boolean(error) || status === 'won' || status === 'lost'}
                revealDelay={Math.min(300, (r + c) * 4)} mineSkin={mineDef.id} cellTheme={cellTheme} flagColor={flagDef.color} flagSkin={flagDef.id} flagMode={flagMode} />))}
            </div>
          </div>
        </div>
        <div className="text-[10px] tracking-[0.25em] uppercase text-slate-500 font-display text-center">{t('game.controlsHint')}</div>
      </main>
      <GameOverModal open={modalOpen} won={status === 'won'} score={score} time={timer}
        livesRemaining={lives} livesTotal={displayLives} difficulty={difficulty}
        playerName={playerName} onSubmit={() => {}} flags={flagsCount}
        onClose={() => setModalOpen(false)} onNewGame={reset} onExit={onExit}
        submitted={submitted} coinsAwarded={coinsAwarded} ratingDelta={ratingDelta}
        noSubmit={practice} practice={offline} mode={mode} opponent={opponent} levelId={infiniteLives && !offline ? null : levelId} />
    </div>
  );
}
