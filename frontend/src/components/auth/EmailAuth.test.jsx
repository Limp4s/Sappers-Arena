import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import AuthGate from './NicknameGate';
import EmailSettings from '../profile/EmailSettings';
import { getToken, getStoredNickname, saveSession } from '../../lib/player';
import { LANGUAGES, t } from '../../lib/i18n';

jest.mock('axios', () => ({ defaults:{}, get:jest.fn(), post:jest.fn() }));

let root, node, emailEnabled;
const onReady=jest.fn();
const get = id => node.querySelector('[data-testid="' + id + '"]');
const click = id => act(async () => get(id).dispatchEvent(new MouseEvent('click',{bubbles:true})));
const input = (id, value) => act(async () => {
  const element=get(id);
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(element,value);
  element.dispatchEvent(new Event('input',{bubbles:true}));
});
const submit = id => act(async () => get(id).closest('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
const request = path => axios.post.mock.calls.find(args => args[0].endsWith(path));
const receipt = {player:{nickname:'VerifiedNick',is_admin:false,email_verified:true},token:'verified-session'};
beforeEach(()=>{
  global.IS_REACT_ACT_ENVIRONMENT=true;
  jest.useFakeTimers(); localStorage.clear(); jest.clearAllMocks(); emailEnabled=true;
  axios.get.mockImplementation(url => {
    if(url.endsWith('/auth/config')) return Promise.resolve({data:{email_enabled:emailEnabled,email_required:emailEnabled}});
    if(url.endsWith('/players/check')) return Promise.resolve({data:{available:true,valid:true}});
    if(url.endsWith('/me')) return Promise.resolve({data:{nickname:'LegacyNick',email_verified:false,is_admin:false}});
    return Promise.reject(new Error('Unexpected request'));
  });
  node=document.createElement('div'); document.body.appendChild(node); root=createRoot(node);
});
afterEach(()=>{act(()=>root.unmount());node.remove();jest.useRealTimers();});
const mountGate = () => act(async () => root.render(<AuthGate onReady={onReady}/>));
const enterRegistration = async () => {
  await input('auth-nick-input','VerifiedNick');
  await act(async () => jest.advanceTimersByTime(400));
  await input('auth-password-input','strong-password');
  if (emailEnabled) await input('auth-email-input','person@example.invalid');
};

test('registration waits for six-digit email verification before storing only canonical session', async () => {
  axios.post.mockImplementation(url => {
    if(url.endsWith('/players/register')) return Promise.resolve({data:{verification_required:true,challenge_id:'register-challenge'}});
    if(url.endsWith('/players/verify-email')) return Promise.resolve({data:receipt});
    return Promise.reject(new Error('Unexpected request'));
  });
  await mountGate(); await enterRegistration();
  expect(get('auth-submit-btn').disabled).toBe(false);
  await submit('auth-submit-btn');
  expect(request('/players/register')[1]).toEqual({nickname:'VerifiedNick',password:'strong-password',email:'person@example.invalid'});
  expect(getToken()).toBe(''); expect(onReady).not.toHaveBeenCalled();
  expect(get('auth-password-input')).toBeNull(); expect(get('auth-email-input')).toBeNull();
  expect(get('email-resend-code').disabled).toBe(true);
  await input('email-code-input','12x3456');
  expect(get('email-code-input').value).toBe('123456');
  await submit('email-code-submit');
  expect(request('/players/verify-email')[1]).toEqual({challenge_id:'register-challenge',code:'123456'});
  expect(onReady).toHaveBeenCalledTimes(1); expect(onReady).toHaveBeenCalledWith({nick:'VerifiedNick',isAdmin:false});
  expect(getStoredNickname()).toBe('VerifiedNick');
  const storage=JSON.stringify(localStorage);
  for(const secret of ['person@example.invalid','strong-password','123456','register-challenge']) expect(storage).not.toContain(secret);
});

test('login by email saves canonical nickname, and legacy nickname login still works when email disabled', async () => {
  axios.post.mockResolvedValue({data:receipt});
  await mountGate(); await click('auth-mode-login');
  await input('auth-nick-input','person@example.invalid'); await input('auth-password-input','strong-password');
  await submit('auth-submit-btn');
  expect(request('/players/login')[1]).toEqual({email:'person@example.invalid',password:'strong-password'});
  expect(getStoredNickname()).toBe('VerifiedNick');
  act(()=>root.unmount()); root=createRoot(node); localStorage.clear();
  emailEnabled=false; axios.post.mockClear(); onReady.mockClear();
  await mountGate(); expect(get('auth-email-input')).toBeNull();
  await click('auth-mode-login'); expect(get('auth-forgot-password')).toBeNull();
  await input('auth-nick-input','LegacyNick'); await input('auth-password-input','strong-password');
  await submit('auth-submit-btn');
  expect(request('/players/login')[1]).toEqual({nickname:'LegacyNick',password:'strong-password'});
  expect(onReady).toHaveBeenCalledTimes(1);
});

test('password recovery uses a generic response, cooldown, invalid-code retry, and no auto-login', async () => {
  axios.post.mockImplementation(url=>{
    if(url.endsWith('/password/forgot')) return Promise.resolve({data:{ok:true,challenge_id:'reset-challenge'}});
    if(url.endsWith('/resend-code')) return Promise.resolve({data:{ok:true}});
    if(url.endsWith('/password/reset')) return Promise.reject({response:{status:400,data:{detail:'PRIVATE'}}});
    return Promise.reject(new Error('Unexpected request'));
  });
  await mountGate(); await click('auth-mode-login'); await click('auth-forgot-password');
  await input('auth-email-input','person@example.invalid'); await submit('auth-submit-btn');
  expect(request('/password/forgot')[1]).toEqual({email:'person@example.invalid'});
  expect(node.textContent).toContain(t('emailAuth.resetSentGeneric'));
  await act(async()=>jest.advanceTimersByTime(61000));
  expect(get('email-resend-code').disabled).toBe(false);
  await click('email-resend-code');
  expect(request('/resend-code')[1]).toEqual({challenge_id:'reset-challenge'});
  expect(get('email-resend-code').disabled).toBe(true);
  await input('email-code-input','123456'); await input('reset-new-password','new-strong-password');
  await input('reset-repeat-password','mismatch');
  expect(get('email-code-submit').disabled).toBe(true);
  await input('reset-repeat-password','new-strong-password'); await submit('email-code-submit');
  expect(get('auth-submit-error').textContent).toContain(t('emailAuth.codeInvalid'));
  expect(node.textContent).not.toContain('PRIVATE');
  axios.post.mockImplementation(url=>url.endsWith('/password/reset') ? Promise.resolve({data:{ok:true}}) : Promise.reject(new Error('Unexpected request')));
  await input('email-code-input','654321'); await submit('email-code-submit');
  expect(request('/password/reset')[1]).toEqual({challenge_id:'reset-challenge',code:'123456',new_password:'new-strong-password'});
  expect(node.textContent).toContain(t('emailAuth.resetDone'));
  expect(onReady).not.toHaveBeenCalled(); expect(getToken()).toBe('');
});

test('legacy account binds email only after authenticated password challenge and valid code', async () => {
  saveSession('LegacyNick','legacy-session',false);
  axios.post.mockImplementation(url=>{
    if(url.endsWith('/email/bind')) return Promise.resolve({data:{verification_required:true,challenge_id:'bind-challenge'}});
    if(url.endsWith('/verify-email')) return Promise.resolve({data:{verified:true,player:{nickname:'LegacyNick',email_verified:true}}});
    return Promise.reject(new Error('Unexpected request'));
  });
  await act(async()=>root.render(<EmailSettings player={{nick:'LegacyNick'}}/>));
  await click('bind-email-open');
  await input('bind-email-input','person@example.invalid'); await input('bind-current-password','strong-password');
  await submit('bind-email-submit');
  expect(request('/email/bind')[1]).toEqual({email:'person@example.invalid',password:'strong-password'});
  expect(request('/email/bind')[2].headers).toEqual({'X-Session-Token':'legacy-session'});
  expect(get('bind-email-input')).toBeNull(); expect(get('email-verified')).toBeNull();
  await input('email-code-input','123456'); await submit('email-code-submit');
  expect(request('/verify-email')[1]).toEqual({challenge_id:'bind-challenge',code:'123456'});
  expect(request('/verify-email')[2].headers).toEqual({'X-Session-Token':'legacy-session'});
  expect(get('email-verified')).toBeTruthy(); expect(getToken()).toBe('legacy-session');
  expect(node.textContent).not.toContain('person@example.invalid');
});

test('email authentication failure never opens practice automatically and all locales have email text', async () => {
  axios.post.mockRejectedValue(new Error('network'));
  await mountGate(); await enterRegistration(); await submit('auth-submit-btn');
  expect(getToken()).toBe(''); expect(onReady).not.toHaveBeenCalled();
  expect(get('auth-submit-error').textContent).toContain(t('emailAuth.unavailable'));
  for(const language of LANGUAGES) {
    for(const key of ['email','loginLabel','code','forgot','resetDone','verified','practice']) expect(t('emailAuth.'+key,language.code)).not.toBe('');
  }
});

test('partial mail configuration blocks signup but allows existing account login by email', async () => {
  axios.get.mockImplementation(url=>url.endsWith('/auth/config')
    ? Promise.resolve({data:{email_enabled:false,email_required:true}})
    : Promise.resolve({data:{available:true,valid:true}}));
  axios.post.mockResolvedValue({data:receipt});
  await mountGate();
  await input('auth-nick-input','VerifiedNick'); await act(async()=>jest.advanceTimersByTime(400));
  await input('auth-password-input','strong-password');
  expect(get('auth-submit-btn').disabled).toBe(true);
  expect(node.textContent).toContain(t('emailAuth.unavailable'));
  await click('auth-mode-login');
  await input('auth-nick-input','person@example.invalid'); await input('auth-password-input','strong-password');
  expect(get('auth-submit-btn').disabled).toBe(false);
  await submit('auth-submit-btn');
  expect(request('/players/login')[1]).toEqual({email:'person@example.invalid',password:'strong-password'});
});