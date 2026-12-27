import { useCallback, useEffect, useRef, useState } from 'react';
import { matchmakingFind, getLobby, cancelLobby, startLobby } from './lobby';
import { getStoredNickname } from './player';
import { t } from './i18n';

export const BATTLE_CONFIGS = {
  simple: { rows:10, cols:10, mines:20, lives:3, mode:'battle_simple', public:true },
  ranked: { rows:10, cols:10, mines:20, lives:2, mode:'battle_ranked', public:true },
};
const normalized = name => String(name || '').trim().toLowerCase();
const statusCode = error => error?.response?.status;
const terminalError = error => [401,403,404,409].includes(statusCode(error));

export function battleOpponent(lobby, playerName) {
  if (!lobby) return null;
  const mine = normalized(playerName);
  if (normalized(lobby.host) === mine) return lobby.guest || null;
  if (normalized(lobby.guest) === mine) return lobby.host || null;
  return null;
}

// Owned by Home, rather than BattlesView. Menu changes cannot dispose a search.
export function useMatchmaking({ playerName, enabled, onMatch }) {
  const account = normalized(playerName);
  const accountRef = useRef(account);
  accountRef.current = account;
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;
  const onMatchRef = useRef(onMatch);
  onMatchRef.current = onMatch;
  const active = useRef(null);
  const [view, setView] = useState(null);
  const [error, setError] = useState(null);

  const isCurrent = useCallback(ctrl => active.current === ctrl && ctrl.owner === accountRef.current && enabledRef.current, []);
  const clearPoll = ctrl => { clearTimeout(ctrl.poll); ctrl.poll = null; };
  const publish = useCallback((ctrl, phase, extra = {}) => {
    if (!isCurrent(ctrl)) return;
    ctrl.phase = phase;
    setView({ kind:ctrl.kind, phase, lobby:ctrl.lobby, startedAt:ctrl.startedAt, ...extra });
  }, [isCurrent]);

  const finish = useCallback((ctrl, reason = null) => {
    clearPoll(ctrl);
    if (active.current !== ctrl) return;
    active.current = null;
    setView(null); setError(reason);
  }, []);

  const launch = useCallback((ctrl, lobby, force = false) => {
    if (!isCurrent(ctrl) || ctrl.launched || (ctrl.cancelRequested && !force)) return false;
    const opponent = battleOpponent(lobby, ctrl.owner);
    if (lobby?.status !== 'playing' || !lobby.code || !opponent) return false;
    ctrl.launched = true;
    const cfg = {
      ...ctrl.config, ...(lobby.config || {}),
      // Public matchmaking mode and identity are fixed by the request/server.
      mode:ctrl.config.mode, difficulty:'battle',
      label:t(ctrl.kind === 'ranked' ? 'battles.rankedTitle' : 'battles.simpleTitle'),
      lobbyCode:lobby.code, opponent,
    };
    finish(ctrl);
    onMatchRef.current?.(cfg);
    return true;
  }, [isCurrent, finish]);

  const pollLoop = useCallback(function poll(ctrl, delay = 1500) {
    if (!isCurrent(ctrl) || ctrl.cancelRequested) return;
    clearPoll(ctrl);
    ctrl.poll = setTimeout(async () => {
      if (!isCurrent(ctrl) || ctrl.cancelRequested) return;
      ctrl.poll = null;
      const task = (async () => {
        let lobby = await getLobby(ctrl.lobby.code);
        ctrl.lobby = lobby;
        if (!isCurrent(ctrl) || ctrl.cancelRequested) return;
        if (launch(ctrl,lobby)) return;
        if (lobby.status === 'waiting' && lobby.host && lobby.guest && battleOpponent(lobby,ctrl.owner)) {
          // Current servers auto-start public matches. The idempotent start
          // endpoint also supports older deployments awaiting a start call.
          lobby = await startLobby(lobby.code);
          ctrl.lobby = lobby;
          if (!isCurrent(ctrl) || ctrl.cancelRequested || launch(ctrl,lobby)) return;
        }
        if (lobby.status !== 'waiting') { finish(ctrl,'battles.searchEnded'); return; }
        publish(ctrl,'waiting');
      })();
      ctrl.inflight = task;
      try { await task; }
      catch (err) {
        if (!isCurrent(ctrl) || ctrl.cancelRequested) return;
        if (terminalError(err) && statusCode(err) !== 409) { finish(ctrl,'battles.searchEnded'); return; }
        publish(ctrl,'waiting',{ notice:'battles.searchReconnecting' });
      } finally {
        if (ctrl.inflight === task) ctrl.inflight = null;
      }
      if (isCurrent(ctrl) && !ctrl.cancelRequested) poll(ctrl);
    },delay);
  }, [isCurrent, launch, finish, publish]);

  const begin = useCallback(async kind => {
    if (active.current || !BATTLE_CONFIGS[kind]) return false;
    if (!enabledRef.current || !accountRef.current) { setError('battles.searchOffline'); return false; }
    const ctrl = {
      owner:accountRef.current, kind, config:BATTLE_CONFIGS[kind],
      startedAt:Date.now(), lobby:null, phase:'finding', poll:null,
      inflight:null, cancelPromise:null, cancelRequested:false, leave:false, launched:false,
    };
    active.current = ctrl;
    setError(null); publish(ctrl,'finding');
    const finding = (async () => {
      const lobby = await matchmakingFind(ctrl.config);
      if (!lobby?.code) throw new Error('Missing lobby');
      ctrl.lobby = lobby;
    })();
    ctrl.inflight = finding;
    try {
      await finding;
      if (!isCurrent(ctrl)) {
        // A late allocation after unmount/account disposal must never launch.
        // Only cancel using the still-authenticated owner, never a new account.
        if (normalized(getStoredNickname()) === ctrl.owner && ctrl.lobby?.code) {
          cancelLobby(ctrl.lobby.code).catch(() => {});
        }
        return false;
      }
      if (ctrl.cancelRequested) return false;
      if (!launch(ctrl,ctrl.lobby)) {
        if (ctrl.lobby.status !== 'waiting') { finish(ctrl,'battles.searchEnded'); return false; }
        publish(ctrl,'waiting'); pollLoop(ctrl,300);
      }
      return true;
    } catch (err) {
      if (isCurrent(ctrl) && !ctrl.cancelRequested) finish(ctrl,'battles.searchFailed');
      return false;
    } finally {
      if (ctrl.inflight === finding) ctrl.inflight = null;
    }
  }, [isCurrent, launch, finish, publish, pollLoop]);

  const cancel = useCallback(async ({ leave = false } = {}) => {
    const ctrl = active.current;
    if (!ctrl) return true;
    ctrl.leave = ctrl.leave || leave;
    if (ctrl.cancelPromise) return ctrl.cancelPromise;
    ctrl.cancelRequested = true;
    clearPoll(ctrl);
    publish(ctrl,'cancelling');
    const cancellation = (async () => {
      // Wait for allocation/start already in flight; a cancellation during the
      // initial request must cancel the lobby it eventually creates as well.
      try { await ctrl.inflight; } catch {}
      if (!isCurrent(ctrl)) return false;
      try {
        if (ctrl.lobby?.code) {
          const code = ctrl.lobby.code;
          await cancelLobby(code);
          // The server cancels only waiting lobbies. If a match won the race
          // and is already playing, joining it prevents abandoning an opponent.
          if (!ctrl.leave) {
            try {
              const latest = await getLobby(code);
              if (!isCurrent(ctrl)) return false;
              if (latest?.status === 'playing') {
                return launch(ctrl,latest,true);
              }
              if (latest?.status === 'waiting' && (normalized(latest.host) === ctrl.owner || normalized(latest.guest) === ctrl.owner)) {
                throw new Error('Cancellation not confirmed');
              }
            } catch (err) {
              if (![403,404].includes(statusCode(err))) throw err;
            }
          }
        }
        finish(ctrl); return true;
      } catch {
        if (isCurrent(ctrl)) {
          if (ctrl.leave) finish(ctrl);
          else publish(ctrl,'cancel_error',{notice:'battles.cancelFailed'});
        }
        return false;
      }
    })();
    ctrl.cancelPromise = cancellation;
    try { return await cancellation; }
    finally { ctrl.cancelPromise = null; }
  }, [isCurrent, publish, finish, launch]);

  const blockOtherGame = useCallback(() => {
    const ctrl = active.current;
    if (!ctrl || !isCurrent(ctrl)) return false;
    publish(ctrl,ctrl.phase,{notice:'battles.cancelBeforeGame'});
    return true;
  }, [isCurrent,publish]);

  useEffect(() => {
    // Cancel/forget only when the owning account or Home goes away, not on tab changes.
    return () => {
      const ctrl=active.current;
      if (!ctrl || ctrl.owner !== account) return;
      active.current=null; ctrl.cancelRequested=true;
      clearPoll(ctrl);
      if (ctrl.lobby?.code && normalized(getStoredNickname()) === ctrl.owner) cancelLobby(ctrl.lobby.code).catch(() => {});
    };
  },[account,enabled]);

  useEffect(() => {
    // Account switching never displays the previous player's queue.
    if (!active.current || active.current.owner !== account || !enabled) {
      setView(null); setError(null);
    }
  },[account,enabled]);

  return { view, error, begin, cancel, blockOtherGame, dismissError:() => setError(null) };
}
