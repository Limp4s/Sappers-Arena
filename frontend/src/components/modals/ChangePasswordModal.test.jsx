import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import ChangePasswordModal from './ChangePasswordModal';
import { finishPasswordChange, getToken, saveSession, getStoredNickname, isPasswordChangePending } from '../../lib/player';
import { LANGUAGES, t } from '../../lib/i18n';

jest.mock('axios', () => ({defaults:{},get:jest.fn(),post:jest.fn()}));

let root,node,enabled,verified;
const onClose=jest.fn(), get=id=>node.querySelector('[data-testid="'+id+'"]');
const click=id=>act(async()=>get(id).dispatchEvent(new MouseEvent('click',{bubbles:true})));
const input=(id,value)=>act(async()=>{
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(get(id),value);
  get(id).dispatchEvent(new Event('input',{bubbles:true}));
});
const submit=id=>act(async()=>get(id).closest('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
const request=path=>axios.post.mock.calls.find(args=>args[0].endsWith(path));
const mount=()=>act(async()=>root.render(<ChangePasswordModal player={{nick:'Owner'}} onClose={onClose}/>));

beforeEach(()=>{
  global.IS_REACT_ACT_ENVIRONMENT=true;
  jest.useFakeTimers();localStorage.clear();jest.clearAllMocks();enabled=true;verified=true;
  saveSession('Owner','old-session',false);
  axios.get.mockImplementation(url=>{
    if(url.endsWith('/auth/config')) return Promise.resolve({data:{email_enabled:enabled,email_required:enabled}});
    if(url.endsWith('/me')) return Promise.resolve({data:{nickname:'Owner',email_verified:verified,is_admin:false}});
    return Promise.reject(new Error('Unexpected request'));
  });
  axios.post.mockImplementation((url,body)=>{
    if(url.endsWith('/change-password/start')) return body.old_password==='wrong'
      ? Promise.reject({response:{status:401}}) : Promise.resolve({data:{confirmation_id:'old-grant',expires_in:300}});
    if(url.endsWith('/change-password/email')) return Promise.resolve({data:{verification_required:true,challenge_id:'email-challenge'}});
    if(url.endsWith('/change-password/verify-code')) return body.code==='123456'
      ? Promise.resolve({data:{confirmation_id:'email-grant',expires_in:300}}) : Promise.reject({response:{status:400}});
    if(url.endsWith('/change-password/finish')) return Promise.resolve({data:{ok:true,token:'new-session'}});
    return Promise.reject(new Error('Unexpected request'));
  });
  node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);
});
afterEach(()=>{act(()=>root.unmount());node.remove();jest.useRealTimers();});

test('old-password proof is required before displaying new password fields',async()=>{
  await mount();
  expect(get('old-password-input')).not.toBeNull();
  expect(get('new-password-input')).toBeNull();
  expect(get('change-password-use-email')).not.toBeNull();
  await input('old-password-input','wrong');
  await submit('change-password-verify-old');
  expect(get('old-password-input')).not.toBeNull();
  expect(get('new-password-input')).toBeNull();
  await input('old-password-input','correct-password');
  await submit('change-password-verify-old');
  expect(get('old-password-input')).toBeNull();
  expect(get('change-password-use-email')).toBeNull();
  expect(get('new-password-input')).not.toBeNull();
  await input('new-password-input','new-password');
  await input('repeat-password-input','mismatch-password');
  expect(get('change-password-submit').disabled).toBe(true);
  await input('repeat-password-input','new-password');
  await submit('change-password-submit');
  expect(request('/change-password/finish')[1]).toEqual({
    confirmation_id:'old-grant',new_password:'new-password',confirm_password:'new-password'});
  expect(getToken()).toBe('new-session');
  expect(get('change-password-msg')).not.toBeNull();
});

test('email button hides old password then requires code before new password',async()=>{
  await mount();
  await click('change-password-use-email');
  expect(request('/change-password/email')[1]).toBeNull();
  expect(get('old-password-input')).toBeNull();
  expect(get('new-password-input')).toBeNull();
  expect(get('email-code-input')).not.toBeNull();
  await input('email-code-input','111111');
  await submit('email-code-submit');
  expect(get('email-code-input')).not.toBeNull();
  expect(get('new-password-input')).toBeNull();
  await input('email-code-input','123456');
  await submit('email-code-submit');
  expect(request('/change-password/verify-code')[1]).toEqual({challenge_id:'email-challenge',code:'111111'});
  expect(get('email-code-input')).toBeNull();
  expect(get('new-password-input')).not.toBeNull();
  await input('new-password-input','new-password');
  await input('repeat-password-input','new-password');
  await submit('change-password-submit');
  expect(request('/change-password/finish')[1].confirmation_id).toBe('email-grant');
});

test('email alternative absent if unverified or not configured',async()=>{
  verified=false;
  await mount();
  expect(get('change-password-use-email')).toBeNull();
  expect(get('old-password-input')).not.toBeNull();
});

test('expired confirmation returns to identity step without preserving password',async()=>{
  await mount();
  await input('old-password-input','correct-password');
  await submit('change-password-verify-old');
  axios.post.mockImplementationOnce(()=>Promise.reject({response:{status:400}}));
  await input('new-password-input','new-password');
  await input('repeat-password-input','new-password');
  await submit('change-password-submit');
  expect(get('old-password-input')).not.toBeNull();
  expect(get('old-password-input').value).toBe('');
  expect(get('new-password-input')).toBeNull();
});

test('late password response does not overwrite another account session',async()=>{
  let respond;
  axios.post.mockImplementationOnce(()=>new Promise(resolve=>{respond=resolve;}));
  const pending=finishPasswordChange('grant','new-password','new-password');
  expect(isPasswordChangePending('old-session','Owner')).toBe(true);
  expect(isPasswordChangePending('other-token','Other')).toBe(false);
  saveSession('Other','other-token',false);
  respond({data:{ok:true,token:'late-owner-token'}});
  await pending;
  expect(getToken()).toBe('other-token');
  expect(getStoredNickname()).toBe('Other');
  expect(isPasswordChangePending('old-session','Owner')).toBe(false);
});

test('all supported languages have the new password-change labels',()=>{
  LANGUAGES.forEach(({code})=>['verifyOldPassword','useEmailCode','passwordConfirmationExpired'].forEach(key=>{
    expect(t('profile.'+key,code)).not.toBe('profile.'+key);
  }));
});
