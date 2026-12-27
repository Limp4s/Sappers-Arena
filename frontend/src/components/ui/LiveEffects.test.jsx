import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import LiveEffects, { LiveEffectsPreference } from './LiveEffects';
import AdminDashboard from '../views/AdminDashboard';
import { validEffect } from '../../lib/liveEffects';

jest.mock('axios', () => ({ post: jest.fn() }));
jest.mock('../../lib/player', () => ({
  authHeaders: () => ({ 'X-Session-Token': 'isolated-test-token' }),
  isOfflineMode: () => false,
  adminResetPassword: jest.fn(), adminResetPlayer: jest.fn(), adminDeletePlayer: jest.fn(), isOwnerNick: () => false
}));
jest.mock('../../lib/lobby', () => ({
  adminPromotePlayer: jest.fn(), adminDemotePlayer: jest.fn(), adminGetStats: jest.fn(),
  adminGetLobbies: jest.fn(), adminDbCheck: jest.fn(), adminListPlayers: jest.fn(() => Promise.resolve({players:[]}))
}));
jest.mock('../../lib/i18n', () => ({ t: key => key, useLang: () => ['ru'] }));

let node, root;
const effect = () => document.querySelector('[data-testid="live-effect"]');
const click = selector => act(async () => document.querySelector(selector).dispatchEvent(new MouseEvent('click', { bubbles:true })));
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT=true;
  jest.useFakeTimers();
  localStorage.clear();
  Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:()=> 'c12df922-2a80-46bb-8c28-06332570ee0d'}});
  Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});
  axios.post.mockReset();
  axios.post.mockResolvedValue({data:{event:null}});
  node=document.createElement('div'); document.body.appendChild(node); root=createRoot(node);
});
afterEach(() => {
  act(()=>root.unmount()); node.remove();
  jest.useRealTimers();
});

test('admin Settings launches only selected whitelisted effect and displays recipient count', async () => {
  axios.post.mockResolvedValue({data:{ok:true,recipients:3,cooldown_seconds:20}});
  await act(async()=>root.render(<AdminDashboard/>));
  await click('[data-testid="admin-tab-settings"]');
  expect(document.querySelector('[data-testid="admin-live-effects"]')).not.toBeNull();
  await click('[data-testid="effect-option-hearts"]');
  await click('[data-testid="launch-live-effect"]');
  expect(axios.post).toHaveBeenCalledWith(expect.stringContaining('/admin/effects'),{effect:'hearts'},expect.objectContaining({headers:{'X-Session-Token':'isolated-test-token'}}));
  expect(document.querySelector('[role="status"]').textContent).toContain('3');
  expect(document.querySelector('[data-testid="launch-live-effect"]').disabled).toBe(true);
  await act(async()=>jest.advanceTimersByTime(20000));
  expect(document.querySelector('[data-testid="launch-live-effect"]').disabled).toBe(false);
});

test('heart overlay and white screen labels are bounded and dismissible, disabled preference opts out',async()=>{
  axios.post.mockResolvedValueOnce({data:{event:{id:'heart-one',effect:'hearts',duration_ms:7000}}});
  await act(async()=>root.render(<><LiveEffects player={{nick:'Player'}}/><LiveEffectsPreference/></>));
  expect(effect().textContent).toContain('ПОЗДРАВЛЯЮ');
  await act(async()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})));
  expect(effect()).toBeNull();
  axios.post.mockResolvedValueOnce({data:{event:{id:'white-one',effect:'white',duration_ms:90000}}});
  await act(async()=>jest.advanceTimersByTime(4000));
  expect(effect().textContent).toContain('ЛОХ');
  await act(async()=>jest.advanceTimersByTime(7000));
  expect(effect()).toBeNull();
  // Dismissed/expired effect cannot replay, and local opt-out immediately unregisters the active tab.
  axios.post.mockResolvedValueOnce({data:{event:{id:'white-one',effect:'white',duration_ms:7000}}});
  await act(async()=>jest.advanceTimersByTime(1000));
  expect(effect()).toBeNull();
  await click('[data-testid="live-effects-preference"]');
  expect(localStorage.getItem('mg_live_effects_disabled_v1')).toBe('1');
  expect(axios.post.mock.calls.some(([,payload])=>payload?.active===false)).toBe(true);
});

test('hidden client unregisters and never displays unknown or malformed server data', async()=>{
  expect(validEffect({id:'bad',effect:'script',duration_ms:5000})).toBeNull();
  expect(validEffect({id:'bad',effect:'snow',duration_ms:0})).toBeNull();
  await act(async()=>root.render(<LiveEffects player={{nick:'Player'}}/>));
  const first=axios.post.mock.calls[0][1].client_id;
  expect(first).toMatch(/^[a-f0-9-]{36}$/);
  Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
  axios.post.mockResolvedValueOnce({data:{event:{id:'snow-late',effect:'snow',duration_ms:7000}}});
  await act(async()=>document.dispatchEvent(new Event('visibilitychange')));
  expect(effect()).toBeNull();
  expect(axios.post.mock.calls.at(-1)[1]).toEqual({client_id:first,active:false});
});
