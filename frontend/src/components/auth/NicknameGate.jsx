import React, { useEffect, useRef, useState } from 'react';
import { ShieldCheck, AlertCircle, Check, Lock, Loader2, LogIn, UserPlus } from 'lucide-react';
import {
  getStoredNickname, isAuthed, isAdmin, validateNickFormat, validatePassword, validateEmail,
  checkNickAvailable, registerNick, loginNick, registerOfflinePractice, fetchAuthConfig,
  verifyEmail, requestPasswordReset, resetPasswordWithCode,
} from '../../lib/player';
import { t, useLang } from '../../lib/i18n';
import EmailCodeForm, { EmailField, authError } from './EmailCodeForm';

export default function AuthGate({ onReady }) {
  const [open, setOpen] = useState(() => !isAuthed());
  const [mode, setMode] = useState('register'); // register | login | forgot | practice
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState(false);
  const [configRetry, setConfigRetry] = useState(0);
  const [nick, setNick] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState(null);
  const [message, setMessage] = useState(null);
  const [challenge, setChallenge] = useState(null);
  const running = useRef(false);
  const ready = useRef(false);
  const onReadyRef = useRef(onReady);
  onReadyRef.current = onReady;
  useLang();

  useEffect(() => {
    if (!open && !ready.current) {
      ready.current = true;
      onReadyRef.current?.({ nick: getStoredNickname(), isAdmin: isAdmin() });
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setConfig(null); setConfigError(false);
    fetchAuthConfig().then(data => { if (alive) setConfig(data); })
      .catch(() => { if (alive) setConfigError(true); });
    return () => { alive = false; };
  }, [open, configRetry]);

  const nicknameMode = mode === 'register' || mode === 'practice';
  const formatError = nicknameMode && nick ? validateNickFormat(nick) : null;
  const pwError = nicknameMode && password ? validatePassword(password) : null;

  useEffect(() => {
    setCheckResult(null);
    if (mode !== 'register' || !nick || formatError || !config) {
      setChecking(false); return;
    }
    let alive = true;
    setChecking(true);
    const timer = setTimeout(async () => {
      try { const data = await checkNickAvailable(nick); if (alive) setCheckResult({ ...data, nickname: nick }); }
      catch { if (alive) setCheckResult(null); }
      finally { if (alive) setChecking(false); }
    }, 350);
    return () => { alive = false; clearTimeout(timer); };
  }, [nick, mode, formatError, config]);

  const setAuthMode = next => {
    if (running.current) return;
    setMode(next); setNick(''); setEmail(''); setPassword(''); setChallenge(null);
    setSubmitError(null); setMessage(null); setCheckResult(null);
  };
  const finish = result => {
    if (ready.current) return;
    ready.current = true;
    setNick(''); setEmail(''); setPassword(''); setChallenge(null);
    setOpen(false);
    onReadyRef.current?.({ nick: result.player.nickname, isAdmin: result.player.is_admin === true });
  };

  const emailEnabled = config?.email_enabled === true;
  const emailRequired = config?.email_required === true;
  const emailUnavailable = emailRequired && !emailEnabled;
  const emailLogin = !config || emailEnabled || emailRequired;
  const emailValid = validateEmail(email);
  const nickAvailable = checkResult?.nickname === nick && checkResult.available === true;
  const canRegister = Boolean(config && !emailUnavailable && !checking && nickAvailable && !formatError && !validatePassword(password) &&
    (!emailEnabled || ((!emailRequired && !email.trim()) || emailValid)));
  const canPractice = Boolean(nick && !formatError && !validatePassword(password));
  const canLogin = Boolean(nick.trim().length >= 3 && password && (!nick.includes('@') || (emailLogin && validateEmail(nick))));
  const canSubmit = mode === 'register' ? canRegister : mode === 'practice' ? canPractice : mode === 'forgot' ? emailEnabled && emailValid : canLogin;

  const handleSubmit = async e => {
    e.preventDefault();
    if (!canSubmit || running.current) return;
    running.current = true; setSubmitting(true); setSubmitError(null); setMessage(null);
    try {
      if (mode === 'forgot') {
        const res = await requestPasswordReset(email);
        if (!res?.challenge_id) throw new Error('Missing challenge');
        setChallenge({ id: res.challenge_id, kind: 'reset' });
        setEmail(''); setPassword('');
      } else if (mode === 'register') {
        const res = await registerNick(nick, password, emailEnabled && email.trim() ? email : undefined);
        if (res?.verification_required) {
          if (!res.challenge_id) throw new Error('Missing challenge');
          setChallenge({ id: res.challenge_id, kind: 'register' });
          setEmail(''); setPassword('');
        } else finish(res);
      } else if (mode === 'practice') {
        finish(await registerOfflinePractice(nick, password));
      } else {
        finish(await loginNick(nick, password));
      }
    } catch (error) {
      setSubmitError(authError(error, mode));
    } finally { running.current = false; setSubmitting(false); }
  };

  const verify = async (code, newPassword) => {
    if (challenge.kind === 'reset') {
      const res = await resetPasswordWithCode(challenge.id, code, newPassword);
      if (res?.ok !== true) throw new Error('Incomplete reset');
      setAuthMode('login'); setMessage(t('emailAuth.resetDone'));
    } else finish(await verifyEmail(challenge.id, code));
  };

  if (!open) return null;
  const title = challenge ? t(challenge.kind === 'reset' ? 'emailAuth.resetPassword' : 'emailAuth.verifyEmail') :
    mode === 'forgot' ? t('emailAuth.forgot') : mode === 'practice' ? t('emailAuth.practice') :
    t(mode === 'register' ? 'auth.identifyTitle' : 'auth.accessTitle');

  return (
    <div className="modal-backdrop" data-testid="auth-gate">
      <div className="glass-panel slide-up rounded-2xl p-6 sm:p-8 max-w-md w-[92%] relative max-h-[92dvh] overflow-y-auto">
        <div className="flex items-center gap-3 mb-2">
          <ShieldCheck size={26} className="neon-cyan shrink-0" />
          <h2 className="font-display text-xl sm:text-2xl font-black tracking-tight neon-cyan">{title}</h2>
        </div>
        {!challenge && <p className="text-xs text-slate-400 mb-4 tracking-[0.1em]">
          {mode === 'practice' ? t('game.practiceNoSubmit') : mode === 'forgot' ? t('emailAuth.forgotHint') : mode === 'register' ? t('auth.identifyHint') : t(emailLogin ? 'emailAuth.loginHint' : 'auth.accessHint')}
        </p>}
        {challenge ? <EmailCodeForm key={challenge.id} challengeId={challenge.id} reset={challenge.kind === 'reset'} onVerify={verify} onCancel={() => setAuthMode(challenge.kind === 'reset' ? 'login' : 'register')} /> : <>
          {['register','login'].includes(mode) && <div className="glass-panel-light rounded-full p-1 flex gap-1 mb-5">
            <button type="button" disabled={submitting} onClick={() => setAuthMode('register')}
              className={'flex-1 px-3 py-1.5 rounded-full font-display text-[10px] font-semibold uppercase flex items-center justify-center gap-1.5 ' + (mode==='register' ? 'bg-[rgba(0,229,255,0.12)] text-[#00E5FF]' : 'text-slate-400')}
              data-testid="auth-mode-register"><UserPlus size={11} /> {t('common.register')}</button>
            <button type="button" disabled={submitting} onClick={() => setAuthMode('login')}
              className={'flex-1 px-3 py-1.5 rounded-full font-display text-[10px] font-semibold uppercase flex items-center justify-center gap-1.5 ' + (mode==='login' ? 'bg-[rgba(0,229,255,0.12)] text-[#00E5FF]' : 'text-slate-400')}
              data-testid="auth-mode-login"><LogIn size={11} /> {t('common.login')}</button>
          </div>}
          {!config && !configError && mode !== 'practice' && <p role="status" className="text-xs text-slate-400 mb-3">{t('auth.connecting')}</p>}
          {(configError || emailUnavailable) && mode !== 'practice' && <div className="text-xs neon-coral mb-3 flex items-center gap-2" role="alert">
            <span>{t('emailAuth.unavailable')}</span><button type="button" disabled={submitting} className="pill" onClick={() => setConfigRetry(v => v + 1)}>{t('leaderboard.refresh')}</button>
          </div>}
          {message && <p role="status" className="text-xs neon-lime mb-3">{message}</p>}
          <form onSubmit={handleSubmit} className="space-y-3">
            {mode !== 'forgot' && <div>
              <label htmlFor="auth-nick-input" className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display block mb-2">
                {mode === 'login' && emailLogin ? t('emailAuth.loginLabel') : t('auth.callsignLabel')}
              </label>
              <div className="relative">
                <input id="auth-nick-input" className="neon-input pr-10" placeholder={mode === 'login' && emailLogin ? t('emailAuth.loginLabel') : t('auth.callsignPlaceholder')}
                  value={nick} onChange={e => setNick(e.target.value.trim())} maxLength={mode === 'login' && emailLogin ? 254 : 20}
                  disabled={submitting} data-testid="auth-nick-input" autoComplete={mode === 'login' ? 'username' : 'username'} spellCheck={false} autoCapitalize="none" autoFocus />
                {mode === 'register' && <div className="absolute right-3 top-1/2 -translate-y-1/2">
                  {checking && <Loader2 size={14} className="text-slate-400 animate-spin" />}
                  {!checking && nickAvailable && <Check size={14} className="neon-lime" />}
                  {!checking && checkResult?.nickname === nick && !checkResult.available && <AlertCircle size={14} className="neon-coral" />}
                </div>}
              </div>
            </div>}
            {(mode === 'forgot' || (mode === 'register' && emailEnabled)) &&
              <EmailField value={email} onChange={setEmail} required={mode === 'forgot' || emailRequired} disabled={submitting} autoFocus={mode === 'forgot'} />
            }
            {mode !== 'forgot' && <div>
              <label htmlFor="auth-password-input" className="text-[10px] tracking-[0.3em] uppercase text-slate-400 font-display block mb-2">{t('auth.passwordLabel')}</label>
              <input id="auth-password-input" type="password" className="neon-input" value={password} onChange={e => setPassword(e.target.value)} maxLength={100}
                disabled={submitting} data-testid="auth-password-input" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} />
            </div>}
            <div className="min-h-[22px] text-[11px] font-mono">
              {formatError && <p className="neon-coral" data-testid="nick-format-error">{t('auth.callsignLabel')}</p>}
              {pwError && <p className="neon-coral">{t('auth.passwordLabel')}</p>}
              {email && !emailValid && <p className="neon-coral">{t('emailAuth.invalidEmail')}</p>}
              {mode === 'register' && nickAvailable && <p className="neon-lime" data-testid="nick-available">{t('auth.callsignAvailable')}</p>}
              {mode === 'register' && checkResult?.nickname === nick && !checkResult.available && checkResult.reason === 'taken' && <p className="neon-coral" data-testid="nick-taken">{t('auth.alreadyTaken')}</p>}
              {submitError && <div role="alert" className="neon-coral flex gap-1.5" data-testid="auth-submit-error"><AlertCircle size={11} /> {submitError}</div>}
            </div>
            <button type="submit" disabled={!canSubmit || submitting} className="neon-btn w-full py-3" data-testid="auth-submit-btn">
              {submitting ? t('auth.connecting') : t(mode === 'register' ? 'common.register' : mode === 'practice' ? 'emailAuth.practice' : mode === 'forgot' ? 'emailAuth.sendCode' : 'common.login')}
            </button>
            {mode === 'register' && <p className="text-[10px] text-slate-500 text-center flex items-center gap-1 justify-center"><Lock size={9} />{t(emailEnabled ? 'emailAuth.registerHint' : 'auth.passwordRequiredHint')}</p>}
            {mode === 'login' && (emailEnabled
              ? <button type="button" className="pill w-full" disabled={submitting} onClick={() => setAuthMode('forgot')} data-testid="auth-forgot-password">{t('emailAuth.forgot')}</button>
              : config && <p className="text-[10px] text-slate-500 text-center">{t('auth.forgotPasswordHint')}</p>)}
            {['practice','forgot'].includes(mode) ? <button type="button" className="pill w-full" disabled={submitting} onClick={() => setAuthMode('login')}>{t('common.back')}</button> :
              <button type="button" className="pill w-full" disabled={submitting} onClick={() => setAuthMode('practice')} data-testid="auth-offline-practice">{t('emailAuth.practice')}</button>}
          </form>
        </>}
      </div>
    </div>
  );
}
