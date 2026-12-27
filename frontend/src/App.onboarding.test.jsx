import React from 'react';
import { createRoot } from 'react-dom/client';
import { act } from 'react-dom/test-utils';
import axios from 'axios';
import App from './App';
import { fetchMe, getStoredNickname } from './lib/player';
import { readOnboarding } from './lib/onboarding';
jest.mock('axios', () => ({post:jest.fn()}));
jest.mock('react-router-dom', () => ({ HashRouter: ({children}) => children, Routes: ({children}) => children, Route: ({element}) => element }), {virtual:true});
jest.mock('./lib/player', () => ({
 getStoredNickname:jest.fn(), isAuthed:()=>true, isAdmin:()=>false, isAdminNick:()=>false,
 fetchMe:jest.fn(), getPlayerId:()=>1, setPlayerId:()=>{}, isOfflineMode:()=>false, authHeaders:()=>({})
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
jest.mock('./components/ui/AchievementBanner', () => () => null);
jest.mock('./components/auth/NicknameGate', () => () => null);
global.IS_REACT_ACT_ENVIRONMENT=true;
let root, node;
function create() {
 node=document.createElement('div'); document.body.appendChild(node); root=createRoot(node);
}
const render=()=>act(async()=>root.render(<App/>));
const click=selector=>act(async()=>node.querySelector(selector).dispatchEvent(new MouseEvent('click',{bubbles:true})));
beforeEach(()=>{
 localStorage.clear(); localStorage.setItem('mg_terms_accepted_v1','1');
 getStoredNickname.mockReturnValue('Alice');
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
