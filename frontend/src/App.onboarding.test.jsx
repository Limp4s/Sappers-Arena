import React from 'react';
import { createRoot } from 'react-dom/client';
import { act } from 'react-dom/test-utils';
import axios from 'axios';
import App from './App';
import { fetchMe, getStoredNickname, getToken, clearSession, isPasswordChangePending } from './lib/player';
import { readOnboarding } from './lib/onboarding';
jest.mock('axios', () => ({post:jest.fn()}));
jest.mock('react-router-dom', () => ({ HashRouter: ({children}) => children, Routes: ({children}) => children, Route: ({element}) => element }), {virtual:true});
jest.mock('./lib/player', () => ({
 getStoredNickname:jest.fn(), isAuthed:()=>true, isAdmin:()=>false, isAdminNick:()=>false,
 fetchMe:jest.fn(), getPlayerId:()=>1, setPlayerId:()=>{}, isOfflineMode:()=>false, authHeaders:()=>({}), getToken:jest.fn(), clearSession:jest.fn(), isPasswordChangePending:jest.fn()
}));
jest.mock('./lib/i18n', () => ({t:k=>k,useLang:()=>{}}));
jest.mock('./lib/levels', () => ({LEVELS:[{id:1,rows:7,cols:7,mines:10,lives:5}]}));
jest.mock('./components/layout/TabsNav', () => () => null);
jest.mock('./components/views/CampaignView', () => ({onStartLevel}) => <button data-testid="manual-level" onClick={()=>onStartLevel({id:1,rows:7,cols:7,mines:10,lives:5})}>Campaign</button>);
jest.mock('./components/views/BattlesView', () => () => null);
jest.mock('./components/views/CustomView', () => () => null);
jest.mock('./components/views/ShopView', () => () => null);
jest.mock('./components/views/LeaderboardView', () => () => null);
jest.mock('./components/views/ProfileView', () => () => null);
jest.mock('./components/views/AdminDashboard', () => () => null);
jest.mock('./components/game/OnlineDuelGame', () => () => null);
jest.mock('./components/game/Minesweeper', () => ({config}) => <div data-testid="mock-game" data-tutorial={String(config.tutorial)}><button data-testid="complete" onClick={config.onTutorialDone}>Complete</button><button data-testid="exit" onClick={config.onExit}>Leave</button></div>);
jest.mock('./components/ui/AchievementBanner', () => ({items}) => <div data-testid="app-achievements">{items.join(',')}</div>);
jest.mock('./components/ui/LiveEffects', () => () => <div data-testid="persistent-live-effects" />);
jest.mock('./components/auth/NicknameGate', () => () => null);
global.IS_REACT_ACT_ENVIRONMENT=true;
let root, node;
function create() {
 node=document.createElement('div'); document.body.appendChild(node); root=createRoot(node);
}
const render=()=>act(async()=>root.render(<App/>));
const click=selector=>act(async()=>node.querySelector(selector).dispatchEvent(new MouseEvent('click',{bubbles:true})));
beforeEach(()=>{
 localStorage.clear(); localStorage.setItem('mg_terms_accepted_v1','1'); localStorage.setItem('mg_privacy_accepted_v2','1');
 getStoredNickname.mockReturnValue('Alice'); getToken.mockReturnValue('test-session'); clearSession.mockClear(); isPasswordChangePending.mockReturnValue(false);
 axios.post.mockReset(); axios.post.mockRejectedValue(new Error('offline'));
 fetchMe.mockReset(); create();
});
afterEach(()=>{act(()=>root.unmount());node.remove()});
test('existing account never flashes onboarding before /me returns',async()=>{
 let resolve;
 fetchMe.mockImplementation(()=>new Promise(r=>{resolve=r}));
 await render();
 expect(node.querySelector('[data-testid="mock-game"]')).toBeNull();
 expect(node.querySelector('[data-testid="onboarding-modal"]')).toBeNull();
 await act(async()=>resolve({nickname:'Alice',onboarding_done:true,is_admin:false}));
 expect(node.querySelector('[data-testid="mock-game"]')).toBeNull();
 expect(readOnboarding('alice')).toBe(true);
});
test('new account opens real tutorial once, local completion survives failed sync and reload',async()=>{
 fetchMe.mockResolvedValue({nickname:'Alice',onboarding_done:false,is_admin:false});
 await render();
 expect(node.querySelector('[data-testid="mock-game"]').dataset.tutorial).toBe('true');
 await click('[data-testid="complete"]');
 expect(readOnboarding('Alice')).toBe(true);
 await click('[data-testid="exit"]');
 expect(node.querySelector('[data-testid="mock-game"]')).toBeNull();
 await act(async()=>root.unmount());node.remove();create();await render();
 expect(node.querySelector('[data-testid="mock-game"]')).toBeNull();
 await click('[data-testid="manual-level"]');
 expect(node.querySelector('[data-testid="mock-game"]').dataset.tutorial).toBe('false');
});

test('updated email privacy notice requires one acceptance without clearing onboarding', async () => {
 localStorage.removeItem('mg_privacy_accepted_v2');
 localStorage.setItem('mg_privacy_accepted_v1','1');
 fetchMe.mockResolvedValue({nickname:'Alice',onboarding_done:true,is_admin:false});
 await render();
 expect(node.querySelector('[data-testid="terms-modal"]')).toBeTruthy();
 expect(node.querySelector('[data-testid="terms-modal"]').textContent).toContain('Brevo');
 await click('[data-testid="terms-accept-btn"]');
 expect(localStorage.getItem('mg_privacy_accepted_v2')).toBe('1');
 expect(node.querySelector('[data-testid="terms-modal"]')).toBeNull();
 expect(readOnboarding('alice')).toBe(true);
});

test('authenticated effect receiver stays mounted through menu and game transitions', async () => {
 fetchMe.mockResolvedValue({nickname:'Alice',onboarding_done:true,is_admin:false});
 await render();
 const receiver = node.querySelector('[data-testid="persistent-live-effects"]');
 expect(receiver).toBeTruthy();
 await click('[data-testid="manual-level"]');
 expect(node.querySelector('[data-testid="mock-game"]')).toBeTruthy();
 expect(node.querySelector('[data-testid="persistent-live-effects"]')).toBe(receiver);
 await click('[data-testid="exit"]');
 expect(node.querySelector('[data-testid="persistent-live-effects"]')).toBe(receiver);
});

test('authenticated account visit exposes only confirmed achievement receipts', async () => {
 fetchMe.mockResolvedValue({nickname:'Alice',onboarding_done:true,is_admin:false,new_unlocked:['secret_01']});
 await render();
 expect(node.querySelector('[data-testid="app-achievements"]').textContent).toBe('secret_01');
});


test('a stale profile failure after password rotation does not clear the new session', async () => {
 let reject;
 fetchMe.mockImplementation(() => new Promise((resolve, fail) => { reject=fail; }));
 await render();
 getToken.mockReturnValue('rotated-session');
 await act(async () => reject({response:{status:401}}));
 expect(clearSession).not.toHaveBeenCalled();
 expect(node.querySelector('[data-testid="persistent-live-effects"]')).toBeTruthy();
});


test('a profile 401 during the in-flight password rotation waits for its new token', async () => {
 let reject;
 fetchMe.mockImplementation(() => new Promise((resolve, fail) => { reject=fail; }));
 await render();
 isPasswordChangePending.mockReturnValue(true);
 await act(async () => reject({response:{status:401}}));
 expect(clearSession).not.toHaveBeenCalled();
 expect(node.querySelector('[data-testid="persistent-live-effects"]')).toBeTruthy();
});
