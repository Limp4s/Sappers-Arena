import React from 'react';
import { Route, Target, Trophy, Crown, ShoppingBag, Swords, Coins, User, Shield } from 'lucide-react';
import { t, useLang } from '../../lib/i18n';

const TABS = [
  { key: 'campaign', labelKey: 'tabs.campaign', icon: Route },
  { key: 'battles', labelKey: 'tabs.battles', icon: Swords },
  { key: 'custom', labelKey: 'tabs.custom', icon: Target },
  { key: 'shop', labelKey: 'tabs.shop', icon: ShoppingBag },
  { key: 'leaderboard', labelKey: 'tabs.leaderboard', icon: Trophy },
  { key: 'profile', labelKey: 'tabs.profile', icon: User },
  { key: 'admin', labelKey: 'tabs.admin', icon: Shield, adminOnly: true },
];

export default function TabsNav({ current, onChange, player }) {
  useLang();
  return (
    <nav className="relative z-10 max-w-[1600px] mx-auto w-full px-4 md:px-6 pt-[calc(env(safe-area-inset-top)+12px)] md:pt-5"
      aria-label={t('appName')} data-testid="tabs-nav">
      <div className="legacy-menu-layout mb-3 md:mb-4">
        <div className="legacy-menu-brand flex items-center gap-3 justify-start min-w-0">
          <div className="w-10 h-10 shrink-0 rounded-lg flex items-center justify-center glass-panel-light pulse-glow">
            <img src="/logo.png" alt="Sappers Arena" className="w-8 h-8 object-contain"/>
          </div>
          <div className="min-w-0">
            <h1 className="font-display text-xl md:text-2xl font-black tracking-tight neon-cyan leading-none md:leading-normal">
              {t('appName')}
            </h1>
            {!!t('tagline') && <p className="text-[9px] tracking-[0.3em] uppercase text-slate-500 font-display mt-1">{t('tagline')}</p>}
          </div>
        </div>
        <div className="legacy-menu-controls">
          <div className="legacy-menu-account flex items-center gap-2 md:gap-3 flex-wrap justify-end">
            {player?.coins !== undefined && (
              <div className="flex items-center gap-1.5 glass-panel-light rounded-full px-3 py-1.5" data-testid="coin-badge" title={t('common.coins')}>
                <Coins size={12} className="neon-gold"/>
                <span className="font-mono text-[12px] neon-gold font-bold">{(Number(player.coins) || 0).toLocaleString()}</span>
              </div>
            )}
            {player?.nick && (
              <button type="button" onClick={() => onChange('profile')} data-testid="player-badge" title={player.nick}
                className="legacy-player-badge flex items-center gap-2 glass-panel-light rounded-full px-3 py-1.5 hover:bg-white/10 transition-colors">
                <span className="w-1.5 h-1.5 shrink-0 rounded-full bg-[#00FF9D] shadow-[0_0_8px_#00FF9D]"/>
                <span className="legacy-nick font-mono text-[12px] text-slate-200 font-bold truncate">{player.nick}</span>
                {player.isAdmin && <span className="flex items-center gap-0.5 text-[9px] font-display tracking-[0.2em] neon-gold border border-[#FFD700]/50 rounded px-1.5 py-0.5 shrink-0">
                  <Crown size={9}/> ADMIN
                </span>}
              </button>
            )}
          </div>
          <div className="legacy-menu-tabs glass-panel rounded-full p-1 flex gap-1 flex-nowrap overflow-x-auto hide-scrollbar md:justify-start md:flex-wrap md:overflow-visible">
            {TABS.filter(tab => !tab.adminOnly || player?.isAdmin).map(({ key, labelKey, icon: Icon }) => (
              <button key={key} type="button" onClick={() => onChange(key)} aria-current={current === key ? 'page' : undefined}
                title={t(labelKey)} aria-label={t(labelKey)} data-testid={`tab-${key}`}
                className={`shrink-0 px-2.5 py-2.5 md:px-3 md:py-2 rounded-full flex items-center gap-1.5 transition-all font-display text-[10px] tracking-[0.2em] font-semibold uppercase ${current === key ? 'bg-[rgba(0,229,255,0.12)] text-[#00E5FF] shadow-[0_0_16px_rgba(0,229,255,0.35)]' : 'text-slate-400 hover:text-slate-200'}`}>
                <Icon className="w-3.5 h-3.5 md:w-3 md:h-3" aria-hidden="true"/>
                <span className="hidden md:inline">{t(labelKey)}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </nav>
  );
}
