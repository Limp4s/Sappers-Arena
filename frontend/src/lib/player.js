import axios from 'axios';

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

// Configure axios to include credentials (cookies)
axios.defaults.withCredentials = true;

const _isBackendReachable = async () => {
  try {
    const res = await fetch(`${API}/health`, { method: 'GET' });
    return !!res && res.ok;
  } catch {
    return false;
  }
};

const KEY_NICK = 'mg_player';
const KEY_ADMIN = 'mg_is_admin';
const KEY_TOKEN = 'mg_session_token';
const KEY_USERS = 'mg_local_users';
const KEY_IDS = 'mg_player_ids';
const KEY_ID_COUNTER = 'mg_player_id_counter';
const ACCOUNT_SCOPED_STORAGE_KEYS = [
  'mg_campaign_progress_v1',
  'mg_dailies_v1',
  'mg_daily_coins_v1',
  'mg_achievements_v1',
];
const OFFLINE_ADMIN_NICK = 'limp4';

export const ADMIN_NICKS = new Set(['limp4']);
export const ROOT_ADMIN_NICK = 'limp4';
export const isOwnerNick = (nick) => (String(nick || '').toLowerCase() === ROOT_ADMIN_NICK);
export const isAdminNick = (nick) => ADMIN_NICKS.has((nick || '').toLowerCase());

export const isOfflineMode = () => {
  try {
    const token = getToken();
    if (!token || token.startsWith('offline-')) return true;
    return false;
  } catch {
    return false;
  }
};

const _randInt = (min, max) => Math.floor(Math.random() * (max - min + 1)) + min;
const _makeGuestNick = () => {
  const suffix = `${Date.now().toString(36)}${_randInt(100, 999)}`.slice(-8);
  return `Guest${suffix}`;
};
const _makeGuestPassword = () => `${crypto.getRandomValues(new Uint32Array(2))[0].toString(16)}${crypto.getRandomValues(new Uint32Array(2))[1].toString(16)}`;

const _loadIds = () => {
  try {
    const raw = localStorage.getItem(KEY_IDS);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
};

const _saveIds = (ids) => {
  localStorage.setItem(KEY_IDS, JSON.stringify(ids || {}));
};

const _nextId = () => {
  try {
    const cur = parseInt(localStorage.getItem(KEY_ID_COUNTER) || '0', 10);
    const next = Number.isFinite(cur) ? cur + 1 : 1;
    localStorage.setItem(KEY_ID_COUNTER, String(next));
    return next;
  } catch {
    return Date.now();
  }
};

export const getPlayerId = (nick) => {
  const key = (nick || '').trim().toLowerCase();
  if (!key) return null;
  if (key === OFFLINE_ADMIN_NICK) return 0;
  const ids = _loadIds();
  return ids[key] ?? null;
};

export const setPlayerId = (nick, id) => {
  try {
    const key = (nick || '').trim().toLowerCase();
    if (!key) return;
    if (key === OFFLINE_ADMIN_NICK) return;
    const n = Number(id);
    if (!Number.isFinite(n)) return;
    const v = Math.max(0, Math.floor(n));
    const ids = _loadIds();
    ids[key] = v;
    _saveIds(ids);
  } catch {}
};

const _ensurePlayerId = (nick) => {
  const key = _userKey(nick);
  if (!key) return null;
  if (key === OFFLINE_ADMIN_NICK) {
    const ids = _loadIds();
    if (ids[key] !== 0) { ids[key] = 0; _saveIds(ids); }
    return 0;
  }
  const ids = _loadIds();
  if (ids[key] != null) return ids[key];
  const id = _nextId();
  ids[key] = id;
  _saveIds(ids);
  return id;
};

export const getStoredNickname = () => localStorage.getItem(KEY_NICK) || '';
export const getToken = () => {
  // Try cookie first (HttpOnly), fallback to localStorage for backward compatibility
  const getCookie = (name) => {
    try {
      const value = `; ${document.cookie}`;
      const parts = value.split(`; ${name}=`);
      if (parts.length === 2) return parts.pop().split(';').shift();
    } catch {}
    return null;
  };
  return getCookie('session_token') || localStorage.getItem(KEY_TOKEN) || '';
};
export const isAuthed = () => {
  const token = getToken();
  return !!(localStorage.getItem(KEY_NICK) && token);
};

const isOnlineToken = (t) => !!t && !(t || '').startsWith('offline-');
export const isAdmin = () => {
  const nick = getStoredNickname();
  const token = getToken();
  if (!isOnlineToken(token) || !nick) return false;
  return localStorage.getItem(KEY_ADMIN) === '1';
};

export const isOwner = () => {
  const nick = getStoredNickname();
  return isAdmin() && isOwnerNick(nick);
};

export const saveSession = (nick, token, admin) => {
  const prevNick = getStoredNickname();
  if (prevNick && prevNick !== nick) {
    try { ACCOUNT_SCOPED_STORAGE_KEYS.forEach((k) => localStorage.removeItem(k)); } catch {}
  }
  const normalizedAdmin = isOnlineToken(token) && admin === true;
  localStorage.setItem(KEY_NICK, nick);
  localStorage.setItem(KEY_TOKEN, token);
  localStorage.setItem(KEY_ADMIN, normalizedAdmin ? '1' : '0');
  try { _ensurePlayerId(nick); } catch {}
};

export const clearSession = () => {
  localStorage.removeItem(KEY_NICK);
  localStorage.removeItem(KEY_TOKEN);
  localStorage.removeItem(KEY_ADMIN);
  try { ACCOUNT_SCOPED_STORAGE_KEYS.forEach((k) => localStorage.removeItem(k)); } catch {}
};

const NICK_RE = /^[\p{L}0-9_-]{3,20}$/u;
export const validateNickFormat = (nick) => {
  if (!nick || nick.length < 3) return 'Minimum 3 characters.';
  if (nick.length > 20) return 'Maximum 20 characters.';
  if (!NICK_RE.test(nick)) return 'Only letters, digits, _ and -.';
  return null;
};
export const validatePassword = (pw) => {
  if (!pw || pw.length < 8) return 'Min 8 characters.';
  if (pw.length > 100) return 'Max 100 characters.';
  return null;
};

const _loadUsers = () => {
  try {
    const raw = localStorage.getItem(KEY_USERS);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
};

const _saveUsers = (users) => {
  localStorage.setItem(KEY_USERS, JSON.stringify(users || {}));
};

const _userKey = (nick) => (nick || '').trim().toLowerCase();

const _toHex = (buf) => Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, '0')).join('');

const _hashPassword = async (pw, salt) => {
  const enc = new TextEncoder();
  const data = enc.encode(`${salt}:${pw}`);
  const digest = await crypto.subtle.digest('SHA-256', data);
  return _toHex(digest);
};

const _makeOfflineToken = (nick) => `offline-${_userKey(nick)}-${Date.now()}`;

const _offlinePlayerDoc = (u) => ({
  nickname: u.nickname,
  is_admin: false,
  id: u.id,
  coins: u.coins ?? 0,
  owned_items: u.owned_items || [],
  rating: u.rating ?? 1000,
});

export const authHeaders = () => {
  const t = getToken();
  // Always send X-Session-Token if we have a valid online token
  // Cookie is also sent automatically by axios withCredentials
  return isOnlineToken(t) ? { 'X-Session-Token': t } : {};
};

export const emitNewUnlocked = (ids) => {
  try {
    const list = Array.isArray(ids) ? ids.map(String).filter(Boolean) : [];
    if (!list.length) return;
    window.dispatchEvent(new CustomEvent('mg:new_unlocked', { detail: list }));
  } catch {}
};

export const ensureOnlineSession = async () => {
  const existing = getToken();
  if (isOnlineToken(existing) && getStoredNickname()) return { nickname: getStoredNickname(), token: existing };
  return null;
};

export const checkNickAvailable = async (nick) => {
  try {
    return (await axios.get(`${API}/players/check`, { params: { nickname: nick } })).data;
  } catch {
    const key = _userKey(nick);
    const users = _loadUsers();
    const valid = !validateNickFormat(nick);
    if (!valid) return { available: false, valid: false };
    const taken = !!users[key] || key === OFFLINE_ADMIN_NICK;
    return {
      available: !taken,
      valid: true,
      reason: taken ? 'taken' : undefined,
      is_admin_nick: isAdminNick(nick),
    };
  }
};

export const validateEmail = email => typeof email === 'string' && email.length <= 254 &&
  /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim());

const authOptions = (authenticated = false) => ({
  timeout: 20000,
  ...(authenticated ? { headers: authHeaders() } : {}),
});

export const fetchAuthConfig = async () => {
  try {
    const data = (await axios.get(API + '/auth/config', authOptions())).data;
    if (typeof data?.email_enabled !== 'boolean') throw new Error('Invalid auth config');
    return { email_enabled: data.email_enabled, email_required: data.email_required === true };
  } catch (error) {
    // Older, pre-email deployments can still use their existing nickname flow.
    if (error?.response?.status === 404) return { email_enabled: false, email_required: false };
    throw error;
  }
};

function saveAuthReceipt(data) {
  const nickname = data?.player?.nickname;
  if (typeof nickname !== 'string' || !nickname || !isOnlineToken(data?.token)) {
    throw new Error('Missing authenticated session');
  }
  saveSession(nickname, data.token, data.player.is_admin === true);
  return data;
}

export const registerNick = async (nick, password, email) => {
  const problem = validateNickFormat(nick) || validatePassword(password);
  if (problem) throw new Error(problem);
  if (email != null && !validateEmail(email)) throw new Error('Invalid email');
  const body = { nickname: nick, password };
  if (email != null) body.email = email.trim();
  const data = (await axios.post(API + '/players/register', body, authOptions())).data;
  if (data?.verification_required === true && data?.challenge_id) return data;
  // Email registration may not downgrade to an unverified legacy/local account.
  if (email != null && data?.player?.email_verified !== true) throw new Error('Email must be verified');
  return saveAuthReceipt(data);
};

export const loginNick = async (identifier, password) => {
  const value = String(identifier || '').trim();
  const login = value.includes('@') ? { email: value } : { nickname: value };
  const data = (await axios.post(API + '/players/login', { ...login, password }, authOptions())).data;
  return saveAuthReceipt(data);
};

export const verifyEmail = async (challengeId, code, binding = false) => {
  const data = (await axios.post(API + '/players/verify-email', { challenge_id: challengeId, code }, authOptions(binding))).data;
  if (binding) {
    if (data?.verified !== true) throw new Error('Verification incomplete');
    return data;
  }
  return saveAuthReceipt(data);
};

export const resendEmailCode = async (challengeId, binding = false) =>
  (await axios.post(API + '/players/resend-code', { challenge_id: challengeId }, authOptions(binding))).data;

export const bindEmail = async (email, password) =>
  (await axios.post(API + '/players/email/bind', { email: email.trim(), password }, authOptions(true))).data;

export const requestPasswordReset = async email =>
  (await axios.post(API + '/players/password/forgot', { email: email.trim() }, authOptions())).data;

export const resetPasswordWithCode = async (challengeId, code, password) =>
  (await axios.post(API + '/players/password/reset', { challenge_id: challengeId, code, new_password: password }, authOptions())).data;

// Explicit offline practice never creates a server account or saves an email/code.
export const registerOfflinePractice = async (nick, password) => {
  const problem = validateNickFormat(nick) || validatePassword(password);
  if (problem) throw new Error(problem);
  const key = _userKey(nick);
  if (key === OFFLINE_ADMIN_NICK) throw new Error('Owner callsign is reserved.');
  const users = _loadUsers();
  let user = users[key];
  if (user) {
    if (await _hashPassword(password, user.salt) !== user.password_hash) throw new Error('Invalid credentials');
  } else {
    const salt = _toHex(crypto.getRandomValues(new Uint8Array(16)));
    user = { id: _ensurePlayerId(nick), nickname: nick, salt, password_hash: await _hashPassword(password, salt),
      is_admin: false, coins: 0, owned_items: [], rating: 500, created_at: Date.now() };
    users[key] = user;
    _saveUsers(users);
  }
  const token = _makeOfflineToken(user.nickname);
  saveSession(user.nickname, token, false);
  return { player: _offlinePlayerDoc(user), token };
};

export const logout = async () => {
  try { await axios.post(`${API}/players/logout`, null, { headers: authHeaders() }); } catch {}
  clearSession();
};

// Two-stage, session-bound password changes; confirmation IDs stay only in the modal state.
export const startPasswordChange = async oldPassword =>
  (await axios.post(API + '/players/change-password/start', { old_password: oldPassword }, authOptions(true))).data;

export const startPasswordChangeEmail = async () =>
  (await axios.post(API + '/players/change-password/email', null, authOptions(true))).data;

export const verifyPasswordChangeCode = async (challengeId, code) =>
  (await axios.post(API + '/players/change-password/verify-code', { challenge_id: challengeId, code }, authOptions(true))).data;

// Prevent an in-flight /me using a just-revoked token from clearing the
// session while the new token is arriving. The marker is account/token scoped.
let pendingPasswordChange = null;
export const isPasswordChangePending = (token, nickname) =>
  !!pendingPasswordChange && pendingPasswordChange.token === token &&
  _userKey(pendingPasswordChange.nickname) === _userKey(nickname);

export const finishPasswordChange = async (confirmationId, password, repeatPassword) => {
  const priorToken = getToken();
  const priorNick = getStoredNickname();
  const marker = {token: priorToken, nickname: priorNick};
  pendingPasswordChange = marker;
  try {
    const data = (await axios.post(API + '/players/change-password/finish', {
      confirmation_id: confirmationId, new_password: password, confirm_password: repeatPassword,
    }, authOptions(true))).data;
    if (data?.ok !== true || !data.token) throw new Error('Password change incomplete');
    if (getToken() === priorToken && getStoredNickname() === priorNick) saveSession(priorNick, data.token, isAdmin());
    return data;
  } finally {
    if (pendingPasswordChange === marker) pendingPasswordChange = null;
  }
};

export const changePassword = async (oldPw, newPw) => {
  try {
    const response = await axios.post(`${API}/players/change-password`, { old_password: oldPw, new_password: newPw }, { headers: authHeaders() });
    
    // Preserve the last server-confirmed role until /me refreshes it.
    if (response.data?.token) {
      saveSession(getStoredNickname(), response.data.token, isAdmin());
    }
    
    return response.data;
  } catch (error) {
    // Re-throw the API error so the UI can show the real message
    throw error;
  }
};

export const fetchMe = async () => {
  const token = getToken();
  if (isOnlineToken(token)) {
    const data = (await axios.get(`${API}/me`, { headers: authHeaders() })).data;
    if (data?.nickname && getToken() === token && _userKey(getStoredNickname()) === _userKey(data.nickname)) {
      localStorage.setItem(KEY_ADMIN, data.is_admin === true ? '1' : '0');
    }
    return data;
  }
  // An offline identity is a local practice account only, never an administrator.
  const nick = getStoredNickname();
  const user = _loadUsers()[_userKey(nick)];
  if (!(token || '').startsWith('offline-') || !user || _userKey(nick) === OFFLINE_ADMIN_NICK) {
    const error = new Error('Not logged in.');
    error.response = { status: 401 };
    throw error;
  }
  return { ..._offlinePlayerDoc(user), onboarding_done: !!user.onboarding_done };
};

export const fetchPlayer = async (nick) => {
  try {
    return (await axios.get(`${API}/players/${encodeURIComponent(nick)}`)).data;
  } catch {
    const key = _userKey(nick);
    const users = _loadUsers();
    const u = users[key];
    if (!u) {
      const e = new Error('Player not found.');
      e.response = { data: { detail: 'Player not found.' } };
      throw e;
    }
    return _offlinePlayerDoc(u);
  }
};

export const fetchAchievementDefs = async () => {
  try {
    return (await axios.get(`${API}/achievements/defs`)).data;
  } catch {
    return { achievements: [] };
  }
};

export const fetchMyAchievements = async () => {
  try {
    if (!isOnlineToken(getToken())) throw new Error('Not logged in.');
    return (await axios.get(`${API}/achievements/me`, { headers: authHeaders() })).data;
  } catch {
    const nick = getStoredNickname();
    return { nickname: nick, unlocked: {}, unlocked_count: 0, offline: true };
  }
};

export const fetchPlayerAchievements = async (nick) => {
  try {
    return (await axios.get(`${API}/achievements/${encodeURIComponent(String(nick || '').trim())}`)).data;
  } catch (e) {
    const err = new Error('Player not found.');
    err.response = e?.response || { data: { detail: 'Player not found.' } };
    throw err;
  }
};

export const purchaseItem = async (itemId) => {
  try {
    return (await axios.post(`${API}/shop/purchase`, { item_id: itemId }, { headers: authHeaders() })).data;
  } catch (error) {
    throw error;
  }
};

export const submitScore = async (body) => {
  try {
    if (!isOnlineToken(getToken())) throw new Error('Not logged in.');
    const nick = getStoredNickname();
    const payload = (nick && nick.trim()) ? { ...body, player_name: nick.trim() } : body;
    return (await axios.post(`${API}/leaderboard`, payload, { headers: authHeaders() })).data;
  } catch (error) {
    throw error;
  }
};

export const adminHeaders = () => authHeaders();
export const sessionHeaders = () => authHeaders();

export const adminListPlayers = async ({ limit = 200 } = {}) => {
  return (await axios.get(`${API}/admin/players`, { params: { limit }, headers: authHeaders() })).data;
};

export async function adminFixNegativeRatings() {
  const res = await axios.post(`${API}/admin/ratings/fix-negative`, {}, { headers: authHeaders() });
  return res?.data;
}

export async function adminGrantRatingWin() {
  const res = await axios.post(`${API}/admin/rating/grant-win`, {}, { headers: authHeaders() });
  return res?.data;
}

export async function adminGrantCoins(amount = 100) {
  const res = await axios.post(`${API}/admin/coins/grant`, {}, { params: { amount }, headers: authHeaders() });
  return res?.data;
}

export async function adminResetAchievements(nickname) {
  const nick = String(nickname || '').trim();
  if (!nick) throw new Error('Missing nickname');
  const res = await axios.post(`${API}/admin/achievements/reset`, { nickname: nick }, { headers: authHeaders() });
  return res?.data;
}

export const getFriends = async () => {
  try {
    return (await axios.get(`${API}/friends`, { headers: authHeaders() })).data;
  } catch {
    return { friends: [] };
  }
};

export const sendFriendRequest = async (nickname) => {
  const nick = String(nickname || '').trim();
  if (!nick) throw new Error('Missing nickname');
  return (await axios.post(`${API}/friends/request`, { nickname: nick }, { headers: authHeaders() })).data;
};

export const acceptFriendRequest = async (nickname) => {
  const nick = String(nickname || '').trim();
  if (!nick) throw new Error('Missing nickname');
  return (await axios.post(`${API}/friends/accept`, { nickname: nick }, { headers: authHeaders() })).data;
};

export const rejectFriendRequest = async (nickname) => {
  const nick = String(nickname || '').trim();
  if (!nick) throw new Error('Missing nickname');
  return (await axios.post(`${API}/friends/reject`, { nickname: nick }, { headers: authHeaders() })).data;
};

export const removeFriend = async (nickname) => {
  const nick = String(nickname || '').trim();
  if (!nick) throw new Error('Missing nickname');
  return (await axios.post(`${API}/friends/remove`, { nickname: nick }, { headers: authHeaders() })).data;
};

export async function adminResetPlayer(nickname) {
  const nick = String(nickname || '').trim();
  if (!nick) throw new Error('Missing nickname');
  const res = await axios.post(`${API}/admin/player/reset`, { nickname: nick }, { headers: authHeaders() });
  return res?.data;
}

export const adminResetPassword = async (nickname) => {
  const nick = String(nickname || '').trim();
  if (!nick) throw new Error('Missing nickname');
  const res = await axios.post(`${API}/admin/player/reset-password`, { nickname: nick }, { headers: authHeaders() });
  return res?.data;
}

export const adminDeletePlayer = async (nickname) => {
  const nick = String(nickname || '').trim();
  if (!nick) throw new Error('Missing nickname');
  return (await axios.delete(`${API}/admin/player/${encodeURIComponent(nick)}`, { headers: authHeaders() })).data;
};
