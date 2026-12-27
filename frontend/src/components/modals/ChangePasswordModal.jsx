import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, Check, Eye, EyeOff, KeyRound, Mail } from 'lucide-react';
import { fetchAuthConfig, fetchMe, finishPasswordChange, isOfflineMode, startPasswordChange,
  startPasswordChangeEmail, validatePassword, verifyPasswordChangeCode } from '../../lib/player';
import { t, useLang } from '../../lib/i18n';
import EmailCodeForm, { authError } from '../auth/EmailCodeForm';

function PasswordField({ id, label, value, onChange, autoComplete, autoFocus, disabled }) {
  const [shown, setShown] = useState(false);
  return <div>
    <label htmlFor={id} className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display block mb-1.5">{label}</label>
    <div className="relative">
      <input id={id} data-testid={id} type={shown ? 'text' : 'password'}
        className="neon-input pr-10" value={value} onChange={event => onChange(event.target.value)}
        autoComplete={autoComplete} autoFocus={autoFocus} disabled={disabled} maxLength={100} required />
      <button type="button" className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
        aria-label={label} aria-pressed={shown} onClick={() => setShown(value => !value)} disabled={disabled}>
        {shown ? <EyeOff size={16}/> : <Eye size={16}/>}
      </button>
    </div>
  </div>;
}

export default function ChangePasswordModal({ player, onClose }) {
  const [stage, setStage] = useState('old');
  const [oldPassword, setOldPassword] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [challenge, setChallenge] = useState(null);
  const [confirmation, setConfirmation] = useState(null);
  const [emailAvailable, setEmailAvailable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);
  const running = useRef(false);
  const offline = isOfflineMode();
  useLang();

  useEffect(() => {
    let alive = true;
    setEmailAvailable(false);
    if (!offline && (player?.nick || player?.nickname)) {
      fetchAuthConfig().then(async config => {
        if (!alive || !config.email_enabled) return;
        const mine = await fetchMe();
        if (alive) setEmailAvailable(mine?.email_verified === true);
      }).catch(() => {});
    }
    return () => { alive = false; };
  }, [player?.nick, player?.nickname, offline]);

  useEffect(() => {
    if (!done) return;
    const timeout = setTimeout(onClose, 1200);
    return () => clearTimeout(timeout);
  }, [done, onClose]);

  const reset = () => {
    setStage('old'); setOldPassword(''); setPassword(''); setRepeat('');
    setChallenge(null); setConfirmation(null); setError(null);
  };
  const authorized = data => {
    if (!data?.confirmation_id) throw new Error('Confirmation missing');
    setConfirmation(data.confirmation_id);
    setOldPassword(''); setChallenge(null); setError(null); setStage('new');
  };
  const verifyOld = async event => {
    event.preventDefault();
    if (!oldPassword || running.current) return;
    running.current = true; setBusy(true); setError(null);
    try { authorized(await startPasswordChange(oldPassword)); }
    catch (e) { setError(e?.response?.status === 401 ? t('emailAuth.currentPasswordInvalid') : authError(e, 'password-change')); }
    finally { running.current = false; setBusy(false); }
  };
  const email = async () => {
    if (!emailAvailable || running.current) return;
    running.current = true; setBusy(true); setError(null); setOldPassword('');
    try {
      const result = await startPasswordChangeEmail();
      if (result?.verification_required !== true || !result.challenge_id) throw new Error('Challenge missing');
      setChallenge(result.challenge_id); setStage('code');
    } catch (e) { setError(authError(e, 'password-change')); }
    finally { running.current = false; setBusy(false); }
  };
  const verifyCode = async code => authorized(await verifyPasswordChangeCode(challenge, code));
  const invalidPassword = !!validatePassword(password);
  const mismatch = password !== repeat;
  const finish = async event => {
    event.preventDefault();
    if (!confirmation || invalidPassword || mismatch || running.current) return;
    running.current = true; setBusy(true); setError(null);
    try {
      await finishPasswordChange(confirmation, password, repeat);
      setConfirmation(null); setPassword(''); setRepeat(''); setDone(true);
    } catch (e) {
      if ([400,401,409].includes(e?.response?.status)) {
        reset(); setError(t('profile.passwordConfirmationExpired'));
      } else setError(authError(e, 'password-change'));
    } finally { running.current = false; setBusy(false); }
  };

  return <div className="modal-backdrop" data-testid="change-password-modal">
    <div className="glass-panel slide-up rounded-2xl p-7 max-w-md w-[92%]">
      <h3 className="font-display font-bold text-xl neon-cyan mb-5 flex items-center gap-2">
        <KeyRound size={18}/>{t('profile.changePassword')}
      </h3>
      {done ? <div role="status" className="neon-lime flex items-center gap-2" data-testid="change-password-msg"><Check size={16}/>{t('profile.passwordUpdated')}</div> :
        stage === 'old' ? <form onSubmit={verifyOld} className="space-y-4" data-testid="password-change-old-form">
          <PasswordField id="old-password-input" label={t('profile.oldPassword')} value={oldPassword}
            onChange={setOldPassword} autoComplete="current-password" autoFocus disabled={busy}/>
          {error && <div role="alert" className="text-xs neon-coral flex gap-1 items-center"><AlertCircle size={12}/>{error}</div>}
          <button type="submit" className="neon-btn w-full" disabled={!oldPassword || busy} data-testid="change-password-verify-old">
            {busy ? t('auth.connecting') : t('profile.verifyOldPassword')}
          </button>
          {emailAvailable && <button type="button" data-testid="change-password-use-email" className="pill w-full flex justify-center items-center gap-2"
            onClick={email} disabled={busy}><Mail size={14}/>{t('profile.useEmailCode')}</button>}
          <button type="button" onClick={onClose} disabled={busy} className="neon-btn neon-btn-coral w-full" data-testid="change-password-cancel">{t('common.cancel')}</button>
        </form> : stage === 'code' ? <EmailCodeForm challengeId={challenge} binding onVerify={verifyCode} onCancel={reset}/> :
          <form onSubmit={finish} className="space-y-4" data-testid="password-change-new-form">
            <PasswordField id="new-password-input" label={t('profile.newPassword')} value={password}
              onChange={setPassword} autoComplete="new-password" autoFocus disabled={busy}/>
            <PasswordField id="repeat-password-input" label={t('profile.repeatNewPassword')} value={repeat}
              onChange={setRepeat} autoComplete="new-password" disabled={busy}/>
            {password && invalidPassword && <p className="text-xs neon-coral">{t('auth.passwordLabel')}</p>}
            {repeat && mismatch && <p className="text-xs neon-coral">{t('profile.passwordsDoNotMatch')}</p>}
            {error && <div role="alert" className="text-xs neon-coral flex gap-1 items-center"><AlertCircle size={12}/>{error}</div>}
            <div className="flex gap-2">
              <button type="submit" className="neon-btn flex-1" disabled={invalidPassword || mismatch || !confirmation || busy}
                data-testid="change-password-submit">{busy ? t('profile.updating') : t('profile.update')}</button>
              <button type="button" onClick={onClose} disabled={busy} className="neon-btn neon-btn-coral" data-testid="change-password-cancel">{t('common.cancel')}</button>
            </div>
          </form>}
    </div>
  </div>;
}
