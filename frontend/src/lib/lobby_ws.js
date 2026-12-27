import { getToken } from './player';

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

const toWsUrl = (httpUrl) => {
  try {
    const u = new URL(httpUrl);
    u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:';
    return u.toString().replace(/\/$/, '');
  } catch {
    const trimmed = (httpUrl || '').replace(/\/$/, '');
    if (trimmed.startsWith('https://')) return `wss://${trimmed.slice('https://'.length)}`;
    if (trimmed.startsWith('http://')) return `ws://${trimmed.slice('http://'.length)}`;
    return trimmed;
  }
};

export function connectLobbyWs(code, { onMessage, onOpen, onClose, onError } = {}) {
  const token = getToken();
  const wsBase = toWsUrl(BACKEND_URL);
  const url = `${wsBase}/api/ws/lobbies/${encodeURIComponent((code || '').toUpperCase())}`;
  const ws = new WebSocket(url);

  let authenticated = false;
  ws.onopen = () => {
    // Session token only in first encrypted message, never in URLs or errors.
    ws.send(JSON.stringify({ type: 'auth', token: token || '' }));
  };
  ws.onmessage = (evt) => {
    try {
      const data = JSON.parse(evt.data);
      if (!authenticated && data?.type === 'init') {
        authenticated = true;
        onMessage?.(data);
        onOpen?.();
        return;
      }
      onMessage?.(data);
    } catch {}
  };
  ws.onerror = (e) => {
    try {
      onError?.({ type: 'error', event: e });
    } catch {}
  };
  ws.onclose = (e) => {
    try {
      onClose?.({ type: 'close', code: e?.code, reason: e?.reason, wasClean: e?.wasClean });
    } catch {}
  };

  const send = (data) => {
    try {
      if (authenticated && ws.readyState === WebSocket.OPEN) { ws.send(JSON.stringify(data)); return true; }
    } catch {}
    return false;
  };

  const close = () => {
    try { ws.close(); } catch {}
  };

  return { ws, send, close };
}
