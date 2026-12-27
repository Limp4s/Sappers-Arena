import axios from 'axios';
import { authHeaders, isOfflineMode } from './player';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL
  || (typeof window !== 'undefined' && ['localhost', '127.0.0.1'].includes(window.location.hostname)
    ? 'http://localhost:8000' : 'https://Sappers-Arena-backend.onrender.com');
const API = BACKEND_URL + '/api';
const PREF_KEY = 'mg_live_effects_disabled_v1';
export const PREF_EVENT = 'sappers:live-effects-pref';
export const EFFECT_KINDS = ['snow', 'confetti', 'hearts', 'white'];

export const effectsEnabled = () => {
  try { return localStorage.getItem(PREF_KEY) !== '1'; } catch { return true; }
};
export const setEffectsEnabled = (enabled) => {
  try { localStorage.setItem(PREF_KEY, enabled ? '0' : '1'); } catch {}
  window.dispatchEvent(new CustomEvent(PREF_EVENT, { detail: Boolean(enabled) }));
};
export const newEffectsClientId = () => {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  // Modern browsers support getRandomValues even if randomUUID is unavailable.
  if (typeof crypto === 'undefined' || !crypto.getRandomValues) return null;
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
};

export async function pollLiveEffect(clientId, active, signal) {
  if (!clientId || isOfflineMode()) return null;
  const headers = authHeaders();
  if (!headers['X-Session-Token']) return null;
  const { data } = await axios.post(API + '/effects/poll', { client_id: clientId, active }, { headers, signal, timeout: 5000 });
  return data?.event || null;
}

export async function broadcastLiveEffect(effect) {
  if (!EFFECT_KINDS.includes(effect)) throw new Error('Invalid effect');
  const headers = authHeaders();
  if (!headers['X-Session-Token']) throw new Error('Online session required');
  return (await axios.post(API + '/admin/effects', { effect }, { headers, timeout: 8000 })).data;
}

export const validEffect = event => {
  if (!event || !EFFECT_KINDS.includes(event.effect) || typeof event.id !== 'string') return null;
  const duration = Number(event.duration_ms);
  if (!Number.isFinite(duration) || duration <= 0) return null;
  return { id: event.id, effect: event.effect, duration_ms: Math.min(7000, duration) };
};
