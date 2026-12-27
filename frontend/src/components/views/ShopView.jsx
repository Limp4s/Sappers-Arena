import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { Coins, Check, ShoppingBag } from 'lucide-react';
import { MINE_ICONS, CELL_THEMES, FX_EFFECTS, FLAG_SKINS, loadEquipped, saveEquipped, getItemCategory, normalizeEquipped } from '../../lib/shop';
import { purchaseItem, isOfflineMode, emitNewUnlocked } from '../../lib/player';
import { SkinPreview, RarityBadge } from '../ui/SkinVisuals';
import { t, useLang } from '../../lib/i18n';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || 'https://Sappers-Arena-backend.onrender.com';
const API = `${BACKEND_URL}/api`;

export default function ShopView({ player, onPlayerUpdate }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [equipped, setEquipped] = useState(() => normalizeEquipped(loadEquipped(player?.nick), player?.owned_items));
  const [buying, setBuying] = useState(null);
  const [msg, setMsg] = useState(null);
  useLang();

  useEffect(() => {
    axios.get(`${API}/shop/items`).then(r => {
      setItems((Array.isArray(r.data) ? r.data : []).filter(item => item && !item.id?.endsWith('_default')));
      setLoading(false);
    }).catch(() => {
      const localCatalog = [];

      Object.entries(MINE_ICONS).forEach(([id, def]) => {
        if (id === 'mine_default') return;
        localCatalog.push({ id, category: 'mine', name: def.name, price: def.price || 0 });
      });
      Object.entries(CELL_THEMES).forEach(([id, def]) => {
        if (id === 'cell_default') return;
        localCatalog.push({ id, category: 'cell', name: def.name, price: def.price || 0 });
      });
      Object.entries(FX_EFFECTS).forEach(([id, def]) => {
        if (id === 'fx_default') return;
        localCatalog.push({ id, category: 'explosion', name: def.name, price: def.price || 0 });
      });
      Object.entries(FLAG_SKINS).forEach(([id, def]) => {
        if (id === 'flag_default') return;
        localCatalog.push({ id, category: 'flag', name: def.name, price: def.price || 0 });
      });

      setItems(localCatalog);
      setLoading(false);
    });
  }, []);

  useEffect(() => {
    setEquipped(normalizeEquipped(loadEquipped(player?.nick), player?.owned_items));
  }, [player?.nick, player?.owned_items]);

  const owned = new Set(player?.owned_items || []);
  // Defaults always owned
  owned.add('mine_default'); owned.add('cell_default'); owned.add('fx_default'); owned.add('flag_default');

  const handleBuy = async (itemId, price) => {
    if (!player || buying) return;
    if (isOfflineMode()) {
      setMsg({ type: 'err', text: 'Purchases require internet connection.' });
      return;
    }
    if ((player.coins || 0) < price) {
      setMsg({ type: 'err', text: t('shop.notEnoughCoins') });
      return;
    }
    setBuying(itemId);
    setMsg(null);
    try {
      const res = await purchaseItem(itemId);
      emitNewUnlocked(res?.new_unlocked);
      onPlayerUpdate(res.player);
      // Auto-equip the new item
      const cat = getItemCategory(itemId);
      if (cat) {
        const next = { ...loadEquipped(player?.nick), [cat === 'explosion' ? 'fx' : cat]: itemId };
        saveEquipped(next, player?.nick);
        setEquipped(next);
      }
      setMsg({ type: 'ok', text: t('shop.acquired').replace('{id}', itemId) });
    } catch (e) {
      const detail = e?.response?.data?.detail || t('shop.purchaseFailed');
      setMsg({ type: 'err', text: detail });
    } finally {
      setBuying(null);
    }
  };

  const handleEquip = (itemId) => {
    const cat = getItemCategory(itemId);
    if (!cat || !owned.has(itemId)) return;
    const slot = cat === 'explosion' ? 'fx' : cat;
    const next = { ...normalizeEquipped(loadEquipped(player?.nick), player?.owned_items), [slot]: itemId };
    saveEquipped(next, player?.nick);
    setEquipped(next);
    setMsg({ type: 'ok', text: t('shop.equippedMsg').replace('{id}', itemId) });
  };

  const renderMeta = (id) => <SkinPreview id={id} />;

  const sortByPrice = (a, b) => {
    const ap = Number(a?.price ?? 0);
    const bp = Number(b?.price ?? 0);
    if (ap !== bp) return ap - bp;
    return String(a?.id || '').localeCompare(String(b?.id || ''));
  };

  const groupedItems = {
    mine: items.filter(i => i.category === 'mine').slice().sort(sortByPrice),
    cell: items.filter(i => i.category === 'cell').slice().sort(sortByPrice),
    explosion: items.filter(i => i.category === 'explosion').slice().sort(sortByPrice),
    flag: items.filter(i => i.category === 'flag').slice().sort(sortByPrice),
  };

  const GROUPS = [
    { key: 'mine', label: t('shop.groups.mine'), defaultItem: { id: 'mine_default', name: t('shop.defaultBomb'), price: 0 } },
    { key: 'cell', label: t('shop.groups.cell'), defaultItem: { id: 'cell_default', name: t('shop.defaultCell'), price: 0 } },
    { key: 'explosion', label: t('shop.groups.explosion'), defaultItem: { id: 'fx_default', name: t('shop.defaultFx'), price: 0 } },
    { key: 'flag', label: t('shop.groups.flag'), defaultItem: { id: 'flag_default', name: t('shop.defaultFlag'), price: 0 } },
  ];

  return (
    <div className="max-w-[1600px] mx-auto w-full px-4 md:px-6 pb-10" data-testid="shop-view">
      <div className="glass-panel rounded-xl p-6 mb-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-2xl md:text-3xl font-black tracking-tight neon-cyan mt-1 flex items-center gap-3">
            <ShoppingBag size={26} /> {t('shop.title')}
          </h2>
          <p className="text-xs text-slate-400 mt-1">{t('shop.blurb')}</p>
        </div>
        <div className="flex items-center gap-2" data-testid="shop-coin-balance">
          <div className="flex items-center gap-2 glass-panel-light rounded-full px-5 py-2.5">
            <Coins size={16} className="neon-gold" />
            <span className="font-mono text-xl font-bold neon-gold">{(player?.coins ?? 0).toLocaleString()}</span>
            <span className="text-[10px] text-slate-500 tracking-[0.2em] uppercase font-display">{t('shop.coins')}</span>
          </div>
        </div>
      </div>

      {msg && (
        <div className={`rounded-lg px-4 py-2 text-xs font-mono mb-4 ${msg.type === 'ok' ? 'neon-lime bg-[#00FF9D]/5 border border-[#00FF9D]/30' : 'neon-coral bg-[#FF2A6D]/5 border border-[#FF2A6D]/30'}`} data-testid="shop-msg">
          {msg.text}
        </div>
      )}

      {loading && <div className="text-center text-slate-500 text-xs py-8">{t('shop.loading')}</div>}

      {!loading && (
        <div className="grid grid-cols-1 gap-6">
          {GROUPS.map(group => (
            <section key={group.key} className="mb-6">
              <h3 className="font-display text-xs font-bold tracking-[0.3em] uppercase text-slate-300 mb-3">
                {group.label}
              </h3>
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
                {/* Default (free) item */}
                <ItemCard
                  item={group.defaultItem}
                  isOwned={true}
                  isEquipped={equipped[group.key === 'explosion' ? 'fx' : group.key] === group.defaultItem.id}
                  preview={renderMeta(group.defaultItem.id)}
                  onEquip={() => handleEquip(group.defaultItem.id)}
                />
                {groupedItems[group.key].map(item => (
                  <ItemCard
                    key={item.id}
                    item={item}
                    isOwned={owned.has(item.id)}
                    isEquipped={equipped[group.key === 'explosion' ? 'fx' : group.key] === item.id}
                    preview={renderMeta(item.id)}
                    disabled={Boolean(buying)}
                    processing={buying === item.id}
                    onBuy={() => handleBuy(item.id, item.price)}
                    onEquip={() => handleEquip(item.id)}
                  />
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}

function ItemCard({ item, isOwned, isEquipped, preview, onBuy, onEquip, disabled, processing }) {
  const nameKey = `shop.items.${item.id}`;
  const localized = t(nameKey);
  const name = localized === nameKey ? item.name : localized;
  return (
    <div
      className={`skin-shop-card rounded-xl p-4 flex flex-col gap-3 border ${
        isEquipped ? 'border-[#00FF9D]/60 shadow-[0_0_18px_rgba(0,255,157,0.25)]' : 'border-white/10'
      }`}
      data-testid={`shop-item-${item.id}`}
    >
      <div className="skin-preview-surface rounded-lg">{preview}</div>
      <div>
        <div className="flex flex-wrap items-start justify-between gap-2"><div className="min-w-0 break-words font-display text-xs font-bold tracking-wider text-slate-200">{name}</div><RarityBadge id={item.id} /></div>
        <div className="flex items-center gap-1 mt-1 text-[11px]">
          {item.price > 0 ? (
            <>
              <Coins size={11} className="neon-gold" />
              <span className="neon-gold font-mono font-bold">{item.price}</span>
            </>
          ) : (
            <span className="text-slate-500 font-mono">{t('shop.free')}</span>
          )}
        </div>
      </div>
      {isOwned ? (
        <button
          onClick={onEquip}
          disabled={isEquipped}
          className={`pill w-full justify-center ${isEquipped ? 'pill-active' : ''}`}
          data-testid={`shop-equip-${item.id}`}
        >
          {isEquipped ? <><Check size={11} /> {t('shop.equipped')}</> : t('shop.equip')}
        </button>
      ) : (
        <button
          onClick={onBuy}
          disabled={disabled}
          className="neon-btn w-full py-2 text-[11px]"
          data-testid={`shop-buy-${item.id}`}
        >
          {processing ? t('shop.buying') : t('shop.buy')}
        </button>
      )}
    </div>
  );
}
