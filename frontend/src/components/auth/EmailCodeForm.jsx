import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, Loader2, MailCheck } from 'lucide-react';
import { validatePassword, resendEmailCode } from '../../lib/player';
import { t, useLang } from '../../lib/i18n';

export const authError = (error, stage) => {
  const status = error?.response?.status;
  // Do not display server payloads that might contain private identifiers or details.
  if (status === 429) return t('emailAuth.wait');
  if (stage === 'practice') return t('emailAuth.invalidLogin');
  if (!status || status >= 500) return t('emailAuth.unavailable');
  if (stage === 'verify') return t('emailAuth.codeInvalid');
  if (stage === 'login' || stage === 'practice') return t('emailAuth.invalidLogin');
  if (stage === 'bind' && [401,403].includes(status)) return t('emailAuth.currentPasswordInvalid');
  return t('auth.failedTryAgain');
};

export function EmailField({ value, onChange, disabled = false, autoFocus = false, id = 'auth-email-input', required = true }) {
  return <div>
    <label htmlFor={id} className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display block mb-2">{t('emailAuth.email')}</label>
    <input id={id} type="email" inputMode="email" className="neon-input" maxLength={254}
      value={value} onChange={event => onChange(event.target.value)} disabled={disabled}
      required={required} autoFocus={autoFocus} data-testid={id} autoComplete="email" spellCheck={false} autoCapitalize="none" />
  </div>;
}

export default function EmailCodeForm({ challengeId, binding = false, reset = false, onVerify, onCancel }) {
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [info, setInfo] = useState(null);
  const [until, setUntil] = useState(() => Date.now() + 60000);
  const [now, setNow] = useState(Date.now);
  const running = useRef(false);
  useLang();
  const remaining = Math.max(0, Math.ceil((until - now) / 1000));
  useEffect(() => {
    if (!remaining) return;
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, [remaining > 0, until]); // eslint-disable-line react-hooks/exhaustive-deps

  const valid = /^\d{6}$/.test(code) && (!reset || (!validatePassword(password) && password === repeat));
  const submit = async e => {
    e.preventDefault();
    if (!valid || running.current) return;
    running.current = true; setBusy(true); setError(null);
    try {
      await onVerify(code, reset ? password : undefined);
      setCode(''); setPassword(''); setRepeat('');
    } catch (e2) {
      setError(authError(e2, 'verify'));
    } finally { running.current = false; setBusy(false); }
  };
  const resend = async () => {
    if (remaining || running.current) return;
    running.current = true; setBusy(true); setError(null); setInfo(null);
    try {
      await resendEmailCode(challengeId, binding);
      setCode(''); setInfo(t('emailAuth.codeSent'));
      setNow(Date.now()); setUntil(Date.now() + 60000);
    } catch (e) {
      if (e?.response?.status === 429) { setNow(Date.now()); setUntil(Date.now() + 60000); }
      setError(authError(e, 'resend'));
    } finally { running.current = false; setBusy(false); }
  };
  return <form onSubmit={submit} className="space-y-3" data-testid="email-code-form">
    <div className="flex items-start gap-2 text-sm text-slate-300">
      <MailCheck size={18} className="neon-gold shrink-0" />
      <p>{t(reset ? 'emailAuth.resetSentGeneric' : 'emailAuth.codeSent')}</p>
    </div>
    <div>
      <label htmlFor="email-verification-code" className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display block mb-2">{t('emailAuth.code')}</label>
      <input id="email-verification-code" className="neon-input" data-testid="email-code-input"
        value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0,6))}
        inputMode="numeric" autoComplete="one-time-code" maxLength={6} disabled={busy}
        required pattern="[0-9]{6}" autoFocus />
    </div>
    {reset && <>
      <div>
        <label htmlFor="reset-new-password" className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display block mb-2">{t('profile.newPassword')}</label>
        <input id="reset-new-password" data-testid="reset-new-password" className="neon-input" type="password" autoComplete="new-password"
          maxLength={100} minLength={8} required disabled={busy} value={password} onChange={e => setPassword(e.target.value)} />
      </div>
      <div>
        <label htmlFor="reset-repeat-password" className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display block mb-2">{t('profile.repeatNewPassword')}</label>
        <input id="reset-repeat-password" data-testid="reset-repeat-password" className="neon-input" type="password" autoComplete="new-password"
          maxLength={100} required disabled={busy} value={repeat} onChange={e => setRepeat(e.target.value)} />
      </div>
      {password && validatePassword(password) && <p className="text-xs neon-coral">{t('auth.passwordLabel')}</p>}
      {repeat && password !== repeat && <p className="text-xs neon-coral">{t('profile.passwordsDoNotMatch')}</p>}
    </>}
    {error && <div role="alert" className="text-xs neon-coral flex gap-2 items-center" data-testid="auth-submit-error"><AlertCircle size={13} />{error}</div>}
    {info && <p role="status" className="text-xs neon-lime">{info}</p>}
    <button type="submit" className="neon-btn w-full py-3" disabled={!valid || busy} data-testid="email-code-submit">
      {busy ? t('auth.connecting') : t(reset ? 'emailAuth.resetPassword' : 'emailAuth.verify')}
    </button>
    <div className="flex justify-between gap-2">
      <button type="button" className="pill" onClick={onCancel} disabled={busy}>{t('common.cancel')}</button>
      <button type="button" className="pill" onClick={resend} disabled={busy || remaining > 0} data-testid="email-resend-code">
        {t('emailAuth.resend')} {remaining > 0 && '(' + remaining + 's)'}
      </button>
    </div>
    {busy && <Loader2 size={12} className="animate-spin mx-auto text-slate-400"/>}
  </form>;
}
