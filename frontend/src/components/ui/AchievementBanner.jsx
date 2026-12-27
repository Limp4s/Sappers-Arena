import React, { useEffect, useRef, useState } from 'react';
import { Trophy } from 'lucide-react';
import { t, useLang } from '../../lib/i18n';
import { getStoredNickname } from '../../lib/player';

// One queue per account for all banner mounts. Receipt retries and duplicate event
// deliveries must not show the same permanent unlock again in this session.
const stores = new Map();
const storageKey = account => 'mg_achievement_toasts_v1:' + account;
function getStore(account) {
  if (!stores.has(account)) {
    let seen = [];
    try {
      const value = JSON.parse(sessionStorage.getItem(storageKey(account)) || '[]');
      if (Array.isArray(value)) seen = value.filter(id => typeof id === 'string');
    } catch {}
    stores.set(account, { pending: [], seen: new Set(seen), hosts: new Set(), listeners: new Set() });
  }
  return stores.get(account);
}
const changed = store => store.listeners.forEach(fn => fn());

export default function AchievementBanner({ items, onDone, textForId }) {
  useLang();
  const account = String(getStoredNickname?.() || '').trim().toLowerCase();
  const host = useRef(Symbol('achievement-banner'));
  const [, update] = useState(0);
  const onDoneRef = useRef(onDone);
  onDoneRef.current = onDone;
  const store = getStore(account);
  const incoming = Array.isArray(items) ? [...new Set(items.filter(id => typeof id === 'string' && id))] : [];
  const incomingKey = JSON.stringify(incoming);

  useEffect(() => {
    const id = host.current;
    const listener = () => update(v => v + 1);
    store.hosts.add(id);
    store.listeners.add(listener);
    changed(store);
    return () => {
      store.hosts.delete(id);
      store.listeners.delete(listener);
      changed(store);
    };
  }, [store]);

  useEffect(() => {
    const ids = JSON.parse(incomingKey);
    if (!ids.length) return;
    let added = false;
    for (const id of ids) {
      if (!store.seen.has(id) && !store.pending.includes(id)) {
        store.pending.push(id);
        added = true;
      }
    }
    if (added) changed(store);
    // Source can clear its event now; the shared queue owns it independently of routing.
    onDoneRef.current?.();
  }, [store, incomingKey]);

  const ownsBanner = store.hosts.values().next().value === host.current;
  const current = ownsBanner ? store.pending[0] : null;
  useEffect(() => {
    if (!current) return;
    store.seen.add(current);
    try { sessionStorage.setItem(storageKey(account), JSON.stringify([...store.seen])); } catch {}
    const timer = setTimeout(() => {
      if (store.pending[0] === current) {
        store.pending.shift();
        changed(store);
      }
    }, 2600);
    return () => clearTimeout(timer);
  }, [store, account, current]);

  if (!current) return null;
  const label = id => {
    if (/^secret_\d{2}$/.test(id)) return t('achievements.secretTitle') || 'Secret achievement';
    try { return textForId?.(id) || t('achievements.items.' + id + '.title') || id.toUpperCase(); }
    catch { return id.toUpperCase(); }
  };

  return (
    <div className="fixed top-14 left-0 right-0 z-[200] px-3 pt-2 pointer-events-none" role="status" aria-live="polite" data-testid="achievement-banner">
      <div className="glass-panel rounded-xl px-4 py-2 border border-[#FFD700]/30 bg-[rgba(255,215,0,0.06)] shadow-[0_0_18px_rgba(255,215,0,0.15)]">
        <div className="flex items-center gap-2">
          <Trophy size={14} className="neon-gold" />
          <div className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display">{t('achievements.toast')}</div>
        </div>
        <div className="mt-1 text-[12px] font-mono text-slate-200">
          <div className="truncate">{label(current)}</div>
          {store.pending.length > 1 && <div className="text-[11px] text-slate-400">+{store.pending.length - 1} {t('achievements.more')}</div>}
        </div>
      </div>
    </div>
  );
}
