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
    <header className="arena-header" data-testid="tabs-nav">
      <div className="arena-header-inner">
        <div className="arena-brand">
          <img src="/logo.png" alt="" className="arena-logo"/>
          <div className="arena-brand-copy">
            <h1>{t('appName')}</h1>
            {!!t('tagline') && <p>{t('tagline')}</p>}
          </div>
        </div>
        <div className="arena-account">
          {player?.coins !== undefined && <div className="arena-balance" data-testid="coin-badge" title={t('common.coins')}>
            <Coins size={16} aria-hidden="true"/><span>{Number(player.coins || 0).toLocaleString()}</span>
          </div>}
          {player?.nick && <button type="button" className="arena-profile" onClick={() => onChange('profile')} data-testid="player-badge" title={player.nick}>
            <User size={16} aria-hidden="true"/><span className="arena-nick">{player.nick}</span>
            {player.isAdmin && <Crown size={13} className="arena-admin-crown" aria-label={t('common.admin')}/>}
          </button>}
        </div>
        <nav className="arena-tabs" aria-label={t('appName')}>
          {TABS.filter(tab => !tab.adminOnly || player?.isAdmin).map(({ key, labelKey, icon: Icon }) => (
            <button type="button" key={key} className={'arena-tab' + (current === key ? ' arena-tab-active' : '')}
              onClick={() => onChange(key)} aria-current={current === key ? 'page' : undefined}
              data-testid={`tab-${key}`} title={t(labelKey)}>
              <Icon size={18} aria-hidden="true"/><span>{t(labelKey)}</span>
            </button>
          ))}
        </nav>
      </div>
    </header>
  );
}
