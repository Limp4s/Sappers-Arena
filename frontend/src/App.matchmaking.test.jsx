import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import App from './App';
import { fetchMe, getStoredNickname } from './lib/player';
import { t, setLang, LANGUAGES } from './lib/i18n';

jest.mock('axios', () => ({ get:jest.fn(), post:jest.fn() }));
jest.mock('react-router-dom',()=>({HashRouter:({children})=>children,Routes:({children})=>children,Route:({element})=>element}),{virtual:true});
jest.mock('./lib/player',()=>({
  getStoredNickname:jest.fn(), isAuthed:()=>true, isAdmin:()=>false, isOfflineMode:()=>false,
  fetchMe:jest.fn(), getPlayerId:()=>1, setPlayerId:()=>{}, authHeaders:()=>({'X-Session-Token':'test-session'}),
  sessionHeaders:()=>({'X-Session-Token':'test-session'}), getToken:()=> 'test-session', isPasswordChangePending:()=>false,
}));
jest.mock('./lib/levels',()=>({LEVELS:[{id:1,rows:7,cols:7,mines:10,lives:5}]}));
jest.mock('./components/views/CampaignView',()=>({onStartLevel})=><button data-testid="manual-level" onClick={()=>onStartLevel({id:1,rows:7,cols:7,mines:10,lives:5})}>Campaign</button>);
jest.mock('./components/views/CustomView',()=>({onStartCustom,onMatchmakingBlocked,matchmakingActive})=><>
  <button data-testid="custom-play" onClick={()=>onStartCustom({mode:'custom',rows:5,cols:5,mines:5,lives:2})}>Custom</button>
  <button data-testid="custom-friend" onClick={()=>matchmakingActive && onMatchmakingBlocked()}>Friend lobby</button>
</>);
jest.mock('./components/views/ShopView',()=>()=> <div data-testid="mock-shop">Shop</div>);
jest.mock('./components/views/LeaderboardView',()=>()=> <div data-testid="mock-leaderboard">Leaderboard</div>);
jest.mock('./components/views/ProfileView',()=>({onBeforeLogout,onLogout})=><button data-testid="mock-logout" onClick={async()=>{await onBeforeLogout();onLogout();}}>Logout</button>);
jest.mock('./components/views/AdminDashboard',()=>()=>null);
jest.mock('./components/game/OnlineDuelGame',()=>({config})=><div data-testid="mock-online-duel" data-opponent={config.opponent} data-mode={config.mode}><button data-testid="exit-duel" onClick={config.onExit}>Leave</button></div>);
jest.mock('./components/game/Minesweeper',()=>()=> <div data-testid="mock-solo-game"/>);
jest.mock('./components/ui/AchievementBanner',()=>()=>null);
jest.mock('./components/auth/NicknameGate',()=>()=>null);

let node,root,lobby,pollFailure;
const code='PRIVATE-CODE-DEV';
const baseLobby={code,host:'Alice',guest:null,status:'waiting',config:{rows:10,cols:10,mines:20,lives:3}};
const get=id=>node.querySelector('[data-testid="'+id+'"]');
const click=id=>act(async()=>get(id).dispatchEvent(new MouseEvent('click',{bubbles:true})));
const tick=ms=>act(async()=>jest.advanceTimersByTime(ms));
const requests=path=>axios.post.mock.calls.filter(call=>call[0].endsWith(path));
const mount=()=>act(async()=>root.render(<App/>));
const start=async()=>{await click('tab-battles');await click('start-simple-battle');};
beforeEach(()=>{
  global.IS_REACT_ACT_ENVIRONMENT=true;
  jest.useFakeTimers(); localStorage.clear(); window.sessionStorage.clear(); jest.clearAllMocks();setLang('ru');
  localStorage.setItem('mg_terms_accepted_v1','1');localStorage.setItem('mg_privacy_accepted_v2','1');
  getStoredNickname.mockReturnValue('Alice');
  fetchMe.mockResolvedValue({nickname:'Alice',is_admin:false,onboarding_done:true});
  lobby={...baseLobby};pollFailure=null;
  axios.post.mockImplementation(url=>{
    if(url.endsWith('/matchmaking/find')) return Promise.resolve({data:lobby});
    if(url.endsWith('/cancel')) {lobby=null;return Promise.resolve({data:{ok:true}});}
    if(url.endsWith('/start')) {lobby={...lobby,status:'playing'};return Promise.resolve({data:lobby});}
    return Promise.resolve({data:{ok:true}});
  });
  axios.get.mockImplementation(url=>{
    if(url.includes('/lobbies/')){
      if(pollFailure)return Promise.reject(pollFailure);
      return lobby?Promise.resolve({data:lobby}):Promise.reject({response:{status:404}});
    }
    return Promise.resolve({data:{}});
  });
  node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);
});
afterEach(()=>{act(()=>root.unmount());node.remove();jest.useRealTimers();});

test('public search persists through tabs, timer continues, authenticated poll launches match once and returns to prior tab',async()=>{
  await mount();await start();
  expect(get('matchmaking-panel')).toBeTruthy();
  expect(get('matchmaking-you').textContent).toContain(t('battles.you'));
  expect(get('matchmaking-you').textContent).toContain('Alice');
  expect(get('matchmaking-opponent').textContent).toContain(t('battles.publicOpponent'));
  expect(node.textContent).not.toContain(code);expect(get('mm-lobby-code')).toBeNull();
  expect(get('matchmaking-time').textContent).toBe('00:00');
  await tick(2100);await click('tab-shop');
  expect(get('matchmaking-panel')).toBeNull();expect(get('matchmaking-tray')).toBeTruthy();
  expect(get('matchmaking-time').textContent).toBe('00:02');
  await tick(2100);await click('tab-leaderboard');
  expect(get('matchmaking-time').textContent).toBe('00:04');
  expect(requests('/cancel')).toHaveLength(0);
  expect(axios.get.mock.calls.some(call=>call[0].includes('/lobbies/')&&call[1].headers['X-Session-Token']==='test-session')).toBe(true);
  lobby={...baseLobby,status:'playing',guest:'Bob'};
  await tick(1600);
  expect(get('mock-online-duel').getAttribute('data-opponent')).toBe('Bob');
  expect(get('mock-online-duel').getAttribute('data-mode')).toBe('battle_simple');
  expect(get('matchmaking-tray')).toBeNull();expect(requests('/matchmaking/find')).toHaveLength(1);
  await click('exit-duel');expect(get('mock-leaderboard')).toBeTruthy();
  await tick(5000);expect(get('mock-online-duel')).toBeNull();expect(requests('/cancel')).toHaveLength(0);
});

test('cancel search from another tab, cleanly allow new search and never start another game meanwhile',async()=>{
  await mount();await start();await click('tab-custom');
  await click('custom-play');expect(get('mock-solo-game')).toBeNull();
  expect(get('matchmaking-tray').textContent).toContain(t('battles.cancelBeforeGame'));
  await click('custom-friend');expect(get('matchmaking-tray')).toBeTruthy();
  await click('cancel-matchmaking-btn');
  expect(requests('/cancel')).toHaveLength(1);expect(get('matchmaking-tray')).toBeNull();
  lobby={...baseLobby,code:'SECOND'};
  await click('tab-battles');await click('start-ranked-battle');
  expect(requests('/matchmaking/find')).toHaveLength(2);expect(get('matchmaking-panel')).toBeTruthy();
});

test('cancel during initial allocation waits for a late lobby, cancels and cannot launch it from an old response',async()=>{
  let resolve;
  axios.post.mockImplementation(url=>{
    if(url.endsWith('/matchmaking/find'))return new Promise(r=>{resolve=r;});
    if(url.endsWith('/cancel')){lobby=null;return Promise.resolve({data:{ok:true}});}
    return Promise.resolve({data:{ok:true}});
  });
  await mount();await start();await click('tab-shop');await click('cancel-matchmaking-btn');
  expect(get('cancel-matchmaking-btn').disabled).toBe(true);
  await act(async()=>resolve({data:baseLobby}));
  expect(requests('/cancel')).toHaveLength(1);expect(get('matchmaking-tray')).toBeNull();
  expect(get('mock-online-duel')).toBeNull();
});

test('guest gets player-relative labels and transient polling failure preserves search and elapsed time',async()=>{
  lobby={...baseLobby,host:'Bob',guest:'Alice'};pollFailure=new Error('network');
  await mount();await start();
  expect(get('matchmaking-you').textContent).toContain('Alice');
  expect(get('matchmaking-opponent').textContent).toContain('Bob');
  expect(get('matchmaking-you').textContent).not.toContain('Bob');
  await click('tab-shop');await tick(1900);
  expect(get('matchmaking-tray').textContent).toContain(t('battles.searchReconnecting'));
  expect(get('matchmaking-time').textContent).toBe('00:01');
  pollFailure=null;lobby={...lobby,status:'playing'};
  await tick(1600);expect(get('mock-online-duel').getAttribute('data-opponent')).toBe('Bob');
});

test('cancel racing a server-started game does not abandon the already matched opponent',async()=>{
  axios.post.mockImplementation(url=>{
    if(url.endsWith('/matchmaking/find'))return Promise.resolve({data:lobby});
    if(url.endsWith('/cancel')){lobby={...baseLobby,status:'playing',guest:'Bob'};return Promise.resolve({data:{ok:true}});}
    return Promise.resolve({data:{ok:true}});
  });
  await mount();await start();await click('tab-shop');await click('cancel-matchmaking-btn');
  expect(get('mock-online-duel').getAttribute('data-opponent')).toBe('Bob');
});

test('all supported locales define new public matchmaking feedback',()=>{
  for(const lang of LANGUAGES) {
    for(const key of ['you','publicOpponent','cancelling','searchFailed','searchEnded','searchReconnecting','cancelFailed','cancelBeforeGame','searchOffline']) expect(t('battles.'+key,lang.code)).not.toBe('');
  }
});
