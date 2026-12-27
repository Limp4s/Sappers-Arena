import React, { useState, useCallback, useEffect, useRef, Suspense, lazy } from 'react';
import axios from 'axios';
import "./App.css";
import "./components/layout/arenaLayout.css";
import { HashRouter, Routes, Route } from "react-router-dom";
import { WifiOff } from 'lucide-react';
import TabsNav from "./components/layout/TabsNav";
import CampaignView from "./components/views/CampaignView";
import BattlesView, { MatchmakingTray } from './components/views/BattlesView';
import CustomView from './components/views/CustomView';
import ShopView from './components/views/ShopView';
import LeaderboardView from './components/views/LeaderboardView';
import ProfileView from './components/views/ProfileView';
import AdminDashboard from './components/views/AdminDashboard';
const MinesweeperGame = lazy(() => import('./components/game/Minesweeper'));
const OnlineDuelGame = lazy(() => import('./components/game/OnlineDuelGame'));
import AchievementBanner from './components/ui/AchievementBanner';
import LiveEffects from './components/ui/LiveEffects';
import AuthGate from './components/auth/NicknameGate';
import { getStoredNickname, isAuthed, fetchMe, getPlayerId, setPlayerId, isOfflineMode, authHeaders, clearSession, getToken, isPasswordChangePending } from "./lib/player";
import { t, useLang } from './lib/i18n';
import { LEVELS } from './lib/levels';
import { useMatchmaking } from './lib/matchmaking';
import { readOnboarding, storeOnboarding, accountKey } from './lib/onboarding';

const DEFAULT_RENDER_BACKEND = 'https://Sappers-Arena-backend.onrender.com';
const BACKEND_URL = (() => {
  const fromEnv = process.env.REACT_APP_BACKEND_URL;
  if (fromEnv) return fromEnv;
  try {
    const host = (window?.location?.hostname || '').toLowerCase();
    if (host === 'localhost' || host === '127.0.0.1') return 'http://localhost:8000';
  } catch {}
  return DEFAULT_RENDER_BACKEND;
})();
const API = `${BACKEND_URL}/api`;

const TERMS_KEY = 'mg_terms_accepted_v1';
const PRIVACY_KEY = 'mg_privacy_accepted_v2';
const PRIVACY_TEXT = `Privacy Policy
Last updated: ${new Date().toISOString().slice(0, 10)}

This Privacy Policy explains how Sappers Arena ("we", "our", "the game") collects and uses information when you use the game.

1) Information we collect
- Account data: nickname and session/authentication data (if you log in). A verified email address is required for new registrations when email verification is enabled, and existing accounts may link one.
- Gameplay data: results, scores, progress, and settings.
- Technical data: IP address, device/browser information, and diagnostic data used for security and bug fixing.
- Storage: we may use local storage/cookies to keep you logged in and remember your preferences.

2) How we use information
- To provide and improve the game and store progress.
- To verify new accounts, support sign-in by verified email and recover account passwords. We use one-time email confirmation and password-reset codes.
- To maintain leaderboards and competitive features.
- To prevent abuse and ensure security.

3) Legal bases (EEA/UK)
Where applicable, we process data based on:
- Performance of a contract (providing the game and saving progress).
- Legitimate interests (security, fraud prevention, improving the game).
- Consent (for optional features, where required).

4) Data sharing
We do not sell your personal data.
We may share limited data with service providers (hosting/infrastructure) only as needed to operate the game.
When email verification or password recovery is enabled, Brevo processes the recipient email address and email message to deliver confirmation and reset codes. Email addresses are not displayed in public player profiles or leaderboards.

5) International transfers
Our service providers may process data outside your country. Where required, we use appropriate safeguards.

6) Data retention
We retain data only as long as necessary for the purposes described above or as required by law.

7) Your rights
Depending on your location, you may have rights to access, correct, delete, or restrict processing of your data.
You may also object to processing or request data portability.

8) Children
The game is not intended for children under 13. If you believe a child has provided personal data, contact us.

9) Contact
Support: limp976@gmail.com`;

function Home() {
  const [termsAccepted, setTermsAccepted] = useState(() => {
    try { return localStorage.getItem(TERMS_KEY) === '1' && localStorage.getItem(PRIVACY_KEY) === '1'; } catch { return false; }
  });
  const [onboarding, setOnboarding] = useState(null);
  const launchedRef = useRef(null);
  const refreshId = useRef(0);
  useLang();
  const [tab, setTab] = useState('campaign');
  const [gameConfig, setGameConfig] = useState(null);
  const [infiniteLives, setInfiniteLives] = useState(false);
  const [newUnlocked, setNewUnlocked] = useState([]);
  const [player, setPlayer] = useState(() => {
    if (isAuthed()) {
      const nick = getStoredNickname();
      const cachedId = getPlayerId(nick);
      return { nick, isAdmin: false, coins: 0, owned_items: [], rating: 500, player_num: cachedId ?? undefined };
    }
    return null;
  });

  useEffect(() => {
    const onCtx = (e) => { try { e.preventDefault(); } catch {} };
    try { window.addEventListener('contextmenu', onCtx); } catch {}
    return () => { try { window.removeEventListener('contextmenu', onCtx); } catch {} };
  }, []);

  const account = accountKey(player?.nick);
  const refreshPlayer = useCallback(async () => {
    if (!account || !isAuthed()) return;
    const id = ++refreshId.current;
    const token = getToken();
    try {
      const data = await fetchMe();
      if (id !== refreshId.current || getToken() !== token || accountKey(getStoredNickname()) !== account || accountKey(data?.nickname) !== account) return;
      const earned = Array.isArray(data?.new_unlocked) ? data.new_unlocked.filter(id => typeof id === 'string' && id) : [];
      if (earned.length) setNewUnlocked(previous => [...new Set([...previous, ...earned])]);
      if (data.player_num != null) {
        try { setPlayerId(data.nickname, data.player_num); } catch {}
      }
      setPlayer((p) => accountKey(p?.nick) === account
        ? ({ ...p, ...data, nick: data.nickname, isAdmin: data.is_admin })
        : p);
      const local = readOnboarding(account);
      const done = local || data.onboarding_done === true;
      if (data.onboarding_done === true) storeOnboarding(account);
      if (done || typeof data.onboarding_done === 'boolean' || isOfflineMode()) {
        setOnboarding({ account, done });
      }
      if (local && data.onboarding_done === false && !isOfflineMode()) {
        axios.post(`${API}/players/onboarding-done`, null, { headers: authHeaders() }).catch(() => {});
      }
    } catch (error) {
      if (id === refreshId.current && getToken() === token && !isPasswordChangePending(token, getStoredNickname()) && accountKey(getStoredNickname()) === account
          && [401, 403].includes(error?.response?.status)) {
        clearSession();
        setPlayer(null);
      }
    }
  }, [account]);

  useEffect(() => {
    launchedRef.current = null;
    setGameConfig(null);
    setNewUnlocked([]);
    if (account && readOnboarding(account)) setOnboarding({ account, done: true });
    else if (account && isOfflineMode()) setOnboarding({ account, done: false });
    else setOnboarding(null);
    refreshPlayer();
    return () => { refreshId.current += 1; };
  }, [account, refreshPlayer]);

  useEffect(() => {
    const onUnlocked = (e) => {
      const ids = Array.isArray(e?.detail) ? e.detail.map(String).filter(Boolean) : [];
      if (!ids.length) return;
      setNewUnlocked(previous => [...new Set([...previous, ...ids])]);
    };
    try { window.addEventListener('mg:new_unlocked', onUnlocked); } catch {}
    return () => { try { window.removeEventListener('mg:new_unlocked', onUnlocked); } catch {} };
  }, []);

  const handlePlayerUpdate = useCallback((updated) => {
    setPlayer((p) => ({
      ...p,
      coins: updated.coins ?? p?.coins ?? 0,
      owned_items: updated.owned_items || p?.owned_items || [],
      rating: updated.rating ?? p?.rating ?? 1000,
    }));
  }, []);

  const startBattle = useCallback((cfg) => setGameConfig(cfg), []);
  const matchmaking = useMatchmaking({
    playerName:player?.nick,
    enabled:termsAccepted && !!player && !isOfflineMode(),
    onMatch:startBattle,
  });
  const { blockOtherGame } = matchmaking;

  const startCampaignLevel = useCallback((level) => {
    if (blockOtherGame()) return;
    setGameConfig({
      rows: level.rows, cols: level.cols, mines: level.mines,
      lives: level.lives, mode: 'campaign', difficulty: 'campaign',
      levelId: level.id, label: `LVL ${String(level.id).padStart(2, '0')}`,
      infiniteLives,
      tutorial: Number(level.id) === 1 && !readOnboarding(account) && !(onboarding?.account === account && onboarding.done),
    });
  }, [infiniteLives, account, onboarding, blockOtherGame]);

  const startCustomGame = useCallback((cfg) => {
    if (!blockOtherGame()) setGameConfig(cfg);
  }, [blockOtherGame]);

  const exitGame = useCallback(() => {
    setGameConfig(null);
    refreshPlayer();
  }, [refreshPlayer]);

  const handleLogout = useCallback(() => {
    refreshId.current += 1;
    setPlayer(null);
    setTab('campaign');
  }, []);

  const finishOnboarding = useCallback(async () => {
    if (!account || accountKey(getStoredNickname()) !== account) return;
    storeOnboarding(account);
    setOnboarding({ account, done: true });
    if (!isOfflineMode()) {
      try {
        await axios.post(`${API}/players/onboarding-done`, null, { headers: authHeaders() });
      } catch {
        // Local completion is durable; the next player refresh retries synchronization.
      }
    }
  }, [account]);

  useEffect(() => {
    if (!account || !termsAccepted || gameConfig || onboarding?.account !== account || onboarding.done || launchedRef.current === account) return;
    launchedRef.current = account;
    startCampaignLevel(LEVELS[0]);
  }, [account, termsAccepted, gameConfig, onboarding, startCampaignLevel]);

  if (!termsAccepted) {
    return (
      <div className="modal-backdrop" data-testid="terms-modal">
        <div className="glass-panel slide-up rounded-2xl p-8 max-w-md w-[92%] relative overflow-hidden">
          <h2 className="font-display text-2xl font-black tracking-tight neon-cyan mb-3">USER AGREEMENT</h2>
          <pre className="text-xs text-slate-300 whitespace-pre-wrap font-mono leading-relaxed bg-black/20 border border-white/10 rounded-lg p-4 max-h-[55vh] overflow-auto">{PRIVACY_TEXT}</pre>
          <button
            className="neon-btn w-full py-3 mt-4"
            onClick={() => {
              localStorage.setItem(TERMS_KEY, '1');
              localStorage.setItem(PRIVACY_KEY, '1');
              setTermsAccepted(true);
            }}
            data-testid="terms-accept-btn"
          >I AGREE</button>
        </div>
      </div>
    );
  }

  if (!player) return <AuthGate onReady={(p) => setPlayer({ ...p, coins: 0, owned_items: [], rating: 1000 })} />;

  // Keep the effect receiver mounted while switching menus and game screens.
  const withEffects = content => <><LiveEffects key="live-effects" player={player} />{content}</>;

  if (gameConfig) {
    const isOnline = !!gameConfig?.lobbyCode && (String(gameConfig?.mode || '').startsWith('battle_') || String(gameConfig?.mode || '').startsWith('lobby'));
    if (isOnline) {
      return withEffects(
        <Suspense fallback={<div className="flex items-center justify-center min-h-screen text-white">Loading...</div>}>
          <OnlineDuelGame config={{ ...gameConfig, player, onExit: exitGame }} onCoinsEarned={refreshPlayer} />
        </Suspense>
      );
    }
    return withEffects(
      <Suspense fallback={<div className="flex items-center justify-center min-h-screen text-white">Loading...</div>}>
        <MinesweeperGame config={{ ...gameConfig, player, onExit: exitGame, onTutorialDone: finishOnboarding }} onCoinsEarned={refreshPlayer} />
      </Suspense>
    );
  }

  return withEffects(
    <div className="min-h-screen w-full" style={{ minHeight: '100dvh' }}>
      <AchievementBanner
        items={newUnlocked}
        onDone={() => setNewUnlocked([])}
        textForId={(id) => t(`achievements.items.${id}.title`)}
      />
      {isOfflineMode() && (
        <div className="fixed top-0 left-0 right-0 bg-yellow-600 text-white text-center py-1 text-sm z-[100] flex items-center justify-center gap-2">
          <WifiOff size={14} />
          <span>{t('profile.offline')}</span>
        </div>
      )}
      <div style={{ height: 25, WebkitAppRegion: 'drag', position: 'sticky', top: 0, zIndex: 50 }} />
      <TabsNav current={tab} onChange={setTab} player={player} />
      <main id="arena-main">
      {tab === 'campaign' && (
        <CampaignView onStartLevel={startCampaignLevel} isAdmin={player.isAdmin}
          infiniteLives={infiniteLives} onToggleInfiniteLives={() => setInfiniteLives((v) => !v)} />
      )}
      {tab === 'battles' && <BattlesView matchmaking={matchmaking} player={player} />}
      {tab === 'custom' && (
        <CustomView
          onStartCustom={startCustomGame}
          onStartCustomWithLobby={startCustomGame}
          matchmakingActive={!!matchmaking.view}
          onMatchmakingBlocked={blockOtherGame}
          player={player}
        />
      )}
      {tab === 'shop' && <ShopView player={player} onPlayerUpdate={handlePlayerUpdate} />}
      {tab === 'leaderboard' && <LeaderboardView />}
      {tab === 'profile' && <ProfileView player={player} onPlayerUpdate={handlePlayerUpdate} onLogout={handleLogout} onBeforeLogout={() => matchmaking.cancel({leave:true})} />}
      {tab === 'admin' && player.isAdmin && <AdminDashboard />}
      </main>
      {tab !== 'battles' && (matchmaking.view || matchmaking.error) && <MatchmakingTray matchmaking={matchmaking} playerName={player?.nick} onOpenBattles={() => setTab('battles')} />}
    </div>
  );
}

function App() {
  return (
    <div className="App">
      <HashRouter>
        <Routes>
          <Route path="/" element={<Home />} />
        </Routes>
      </HashRouter>
    </div>
  );
}

export default App;
