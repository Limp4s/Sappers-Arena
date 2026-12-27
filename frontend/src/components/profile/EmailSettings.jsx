import React, { useEffect, useRef, useState } from 'react';
import { Mail, CheckCircle2 } from 'lucide-react';
import { bindEmail, fetchAuthConfig, fetchMe, isOfflineMode, validateEmail, verifyEmail } from '../../lib/player';
import { t, useLang } from '../../lib/i18n';
import EmailCodeForm, { EmailField, authError } from '../auth/EmailCodeForm';

export default function EmailSettings({ player }) {
  const [config, setConfig] = useState(null);
  const [verified, setVerified] = useState(player?.email_verified === true);
  const [loadError, setLoadError] = useState(false);
  const [retry, setRetry] = useState(0);
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [challenge, setChallenge] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const running = useRef(false);
  const offline = isOfflineMode();
  useLang();

  useEffect(() => {
    setOpen(false); setEmail(''); setPassword(''); setChallenge(null); setError(null);
    setConfig(null); setLoadError(false); setVerified(player?.email_verified === true);
    if (offline || !player?.nick) return;
    let alive = true;
    fetchAuthConfig().then(async data => {
      if (!alive) return;
      if (data.email_enabled) {
        const mine = await fetchMe();
        if (!alive) return;
        // Keep only verification state. The private email is never shown or persisted.
        setVerified(mine?.email_verified === true);
      }
      setConfig(data);
    }).catch(() => { if (alive) setLoadError(true); });
    return () => { alive = false; };
  }, [player?.nick, offline, retry]); // eslint-disable-line react-hooks/exhaustive-deps

  const cancel = () => {
    setOpen(false); setEmail(''); setPassword(''); setChallenge(null); setError(null);
  };
  const submit = async e => {
    e.preventDefault();
    if (running.current || !validateEmail(email) || !password) return;
    running.current = true; setBusy(true); setError(null);
    try {
      const result = await bindEmail(email, password);
      if (result?.verification_required !== true || !result.challenge_id) throw new Error('Missing challenge');
      setChallenge(result.challenge_id); setEmail(''); setPassword('');
    } catch (e2) { setError(authError(e2, 'bind')); }
    finally { running.current = false; setBusy(false); }
  };
  const verify = async code => {
    await verifyEmail(challenge, code, true);
    setVerified(true); cancel();
  };

  if (offline || (config?.email_enabled === false && !config?.email_required)) return null;
  return <section className="glass-panel-light rounded-xl p-4" data-testid="email-settings">
    <div className="flex items-center justify-between gap-2">
      <div className="flex items-center gap-2 text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display">
        <Mail size={14} className="neon-cyan"/> {t('emailAuth.email')}
      </div>
      {verified && <span className="flex items-center gap-1 neon-lime text-xs" data-testid="email-verified"><CheckCircle2 size={13}/>{t('emailAuth.verified')}</span>}
    </div>
    {!config && !loadError && <p className="text-xs text-slate-400 mt-2" role="status">{t('auth.connecting')}</p>}
    {(loadError || (config?.email_required && !config?.email_enabled)) && <div role="alert" className="mt-2 text-xs neon-coral">{t('emailAuth.unavailable')}
      <button className="pill ml-2" onClick={() => setRetry(v => v + 1)}>{t('leaderboard.refresh')}</button>
    </div>}
    {config?.email_enabled && !verified && !open && <div className="space-y-2 mt-3">
      <p className="text-xs text-slate-400">{t('emailAuth.bindHint')}</p>
      <button type="button" className="neon-btn w-full" data-testid="bind-email-open" onClick={() => setOpen(true)}>{t('emailAuth.bind')}</button>
    </div>}
    {config?.email_enabled && !verified && open && <div className="mt-3">
      {challenge ? <EmailCodeForm challengeId={challenge} binding onVerify={verify} onCancel={cancel}/> :
        <form className="space-y-3" onSubmit={submit} data-testid="bind-email-form">
          <EmailField id="bind-email-input" value={email} onChange={setEmail} disabled={busy}/>
          <div>
            <label htmlFor="bind-current-password" className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display block mb-2">{t('profile.oldPassword')}</label>
            <input id="bind-current-password" data-testid="bind-current-password" type="password" className="neon-input" maxLength={100}
              autoComplete="current-password" disabled={busy} value={password} onChange={e => setPassword(e.target.value)} />
          </div>
          {error && <p role="alert" className="text-xs neon-coral">{error}</p>}
          <div className="flex gap-2">
            <button type="submit" className="neon-btn flex-1" data-testid="bind-email-submit" disabled={!validateEmail(email) || !password || busy}>
              {busy ? t('auth.connecting') : t('emailAuth.sendCode')}
            </button>
            <button type="button" className="neon-btn neon-btn-coral" disabled={busy} onClick={cancel}>{t('common.cancel')}</button>
          </div>
        </form>}
    </div>}
  </section>;
}
