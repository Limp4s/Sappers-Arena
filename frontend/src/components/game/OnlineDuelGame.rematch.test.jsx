import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import OnlineDuelGame from './OnlineDuelGame';

jest.mock('axios', () => ({ get:jest.fn(), post:jest.fn() }));
jest.mock('../../lib/player', () => ({
  sessionHeaders:()=>({'X-Session-Token':'test-token'}),
  getToken:()=> 'test-token', getStoredNickname:()=> 'rematch-tester'
}));
jest.mock('../../lib/sounds',()=>({sfx:{click:jest.fn(),reveal:jest.fn(),flag:jest.fn(),unflag:jest.fn(),explosion:jest.fn(),lifeLost:jest.fn()}}));
jest.mock('../../lib/i18n',()=>({t:key=>key,useLang:()=>{},getLang:()=> 'en'}));

let sockets, node, root, previous;
class MockSocket {
  static OPEN=1;
  constructor(url) { this.url=url; this.readyState=1; this.send=jest.fn(); sockets.push(this); }
  close(){ this.readyState=3; }
  emit(msg){ this.onmessage({data:JSON.stringify(msg)}); }
  messages(){ return this.send.mock.calls.map(args=>JSON.parse(args[0])); }
  disconnect(){ this.readyState=3; this.onclose({code:1006}); }
}
const cfg = (nick, opponent, onExit, mode='battle_simple') => ({rows:2,cols:2,mines:1,lives:3,mode,difficulty:'battle',
  player:{nick},opponent,onExit,lobbyCode:'ROOM01'});
const init=(round_id,player,opponent,status='playing',extra={})=>({type:'init',round_id,role:player==='alice'?'host':'guest',opponent,status,server_now:100,started_at:100,
  config:{mines:1},your_lives:3,opp_lives:3,your_safe:0,opp_safe:0,your_cells:[],opp_cells:[],rematch_votes:[],...extra});
const result=(round,winner)=>({type:'duel_over',round_id:round,winner,game_ids:{alice:round+'-alice',bob:round+'-bob'},
  results:{alice:{score:winner==='alice'?300:100,time_seconds:6,lives_remaining:winner==='alice'?3:0},bob:{score:winner==='bob'?300:100,time_seconds:6,lives_remaining:winner==='bob'?3:0}}});
const by=(side,id)=>node.querySelector('[data-side="'+side+'"] [data-testid="'+id+'"]');
const click=(side,id)=>act(async()=>by(side,id).dispatchEvent(new MouseEvent('click',{bubbles:true})));
const emit=(socket,msg)=>act(async()=>socket.emit(msg));
const broadcast=msg=>act(async()=>sockets.slice(0,2).forEach(socket=>socket.emit(msg)));
const mountSingle=async (exit,mode='battle_simple')=>{
  await act(async()=>root.render(<div data-side="a"><OnlineDuelGame config={cfg('alice','bob',exit,mode)}/></div>));
  act(()=>sockets[0].onopen());
  await emit(sockets[0],init('r1','alice','bob'));
  await emit(sockets[0],result('r1','alice'));
};
beforeEach(()=>{
  global.IS_REACT_ACT_ENVIRONMENT=true;
  previous=global.WebSocket; global.WebSocket=MockSocket; sockets=[];
  jest.useFakeTimers(); localStorage.clear(); jest.clearAllMocks();
  axios.post.mockImplementation((url,body)=>Promise.resolve({data:{coins_awarded:5,rating_delta:0,entry:{score:body.game_id.endsWith('alice')?101:202}}}));
  node=document.createElement('div');document.body.appendChild(node);root=createRoot(node);
});
afterEach(()=>{act(()=>root.unmount());node.remove();jest.useRealTimers();global.WebSocket=previous;});

test('both winner and loser accept rematch, survive old 15-second deadline, play and settle second round once',async()=>{
  const exitA=jest.fn(),exitB=jest.fn(),coinsA=jest.fn(),coinsB=jest.fn();
  await act(async()=>root.render(<><div data-side="a"><OnlineDuelGame config={cfg('alice','bob',exitA)} onCoinsEarned={coinsA}/></div>
    <div data-side="b"><OnlineDuelGame config={cfg('bob','alice',exitB)} onCoinsEarned={coinsB}/></div></>));
  act(()=>sockets.forEach(s=>s.onopen()));
  await emit(sockets[0],init('r1','alice','bob'));
  await emit(sockets[1],init('r1','bob','alice'));
  await broadcast(result('r1','alice'));
  expect(axios.post.mock.calls.map(args=>args[1].game_id).sort()).toEqual(['r1-alice','r1-bob']);
  expect(by('a','game-over-modal').textContent).toContain('game.youWon');
  expect(by('b','game-over-modal').textContent).toContain('game.youLost');
  await click('a','new-game-btn');
  await broadcast({type:'rematch_wait',round_id:'r1',who:'alice',votes:['alice'],expires_in:15});
  expect(by('a','new-game-btn').disabled).toBe(true);
  await click('b','new-game-btn');
  expect(sockets[0].messages()).toContainEqual({type:'rematch',round_id:'r1'});
  expect(sockets[1].messages()).toContainEqual({type:'rematch',round_id:'r1'});
  await broadcast({type:'rematch_start',round_id:'r2',previous_round_id:'r1',status:'playing',server_now:101,started_at:101,
    config:{mines:1},your_lives:3,opp_lives:3,your_safe:0,opp_safe:0,your_cells:[],opp_cells:[]});
  act(()=>jest.advanceTimersByTime(16000));
  expect(exitA).not.toHaveBeenCalled();expect(exitB).not.toHaveBeenCalled();
  expect(by('a','game-over-modal')).toBeNull();expect(by('b','game-over-modal')).toBeNull();
  await click('a','grid-cell-0-0');await click('b','grid-cell-0-0');
  expect(sockets[0].messages()).toContainEqual({type:'open',r:0,c:0,round_id:'r2'});
  expect(sockets[1].messages()).toContainEqual({type:'open',r:0,c:0,round_id:'r2'});
  // Old result and old board updates can arrive after a reconnect/new game.
  await broadcast(result('r1','alice'));
  await broadcast({type:'player_update',round_id:'r1',player:'alice',changes:[{r:0,c:0,revealed:true,adjacent:1}],lives:0,safe:1});
  expect(axios.post).toHaveBeenCalledTimes(2);
  expect(by('a','grid-cell-0-0').className).toContain('cell-hidden');
  await broadcast(result('r2','bob'));
  await broadcast(result('r2','bob'));
  expect(axios.post.mock.calls.map(args=>args[1].game_id).sort()).toEqual(['r1-alice','r1-bob','r2-alice','r2-bob']);
  expect(coinsA).toHaveBeenCalledTimes(2);expect(coinsB).toHaveBeenCalledTimes(2);
  expect(by('a','game-over-modal').textContent).toContain('game.youLost');
  expect(by('b','game-over-modal').textContent).toContain('game.youWon');
});

test('unanswered rematch expires and cancels vote without leaving, then allows a retry',async()=>{
  const exit=jest.fn(); await mountSingle(exit);
  await click('a','new-game-btn');
  act(()=>jest.advanceTimersByTime(15001));
  expect(exit).not.toHaveBeenCalled();
  expect(sockets[0].messages()).toContainEqual({type:'rematch_cancel',round_id:'r1'});
  expect(by('a','rematch-notice').textContent).toContain('game.rematchTimeout');
  expect(by('a','new-game-btn').disabled).toBe(false);
  await click('a','new-game-btn');
  expect(sockets[0].messages().filter(msg=>msg.type==='rematch')).toHaveLength(2);
});

test('reconnect to a new round clears queued old vote/dialog and stale socket cannot evict current connection',async()=>{
  const exit=jest.fn(); await mountSingle(exit);
  act(()=>sockets[0].disconnect());
  await click('a','new-game-btn');
  expect(by('a','rematch-notice').textContent).toContain('game.rematchReconnecting');
  act(()=>jest.advanceTimersByTime(601));
  expect(sockets).toHaveLength(2);
  act(()=>sockets[1].onopen());
  await emit(sockets[1],init('r2','alice','bob','playing',{started_at:102}));
  expect(by('a','game-over-modal')).toBeNull();
  expect(sockets[1].messages().filter(m=>m.type==='rematch')).toHaveLength(0);
  act(()=>sockets[0].disconnect());
  await emit(sockets[0],result('r1','bob'));
  act(()=>jest.advanceTimersByTime(16000));
  expect(sockets).toHaveLength(2);
  expect(exit).not.toHaveBeenCalled();
  await click('a','grid-cell-0-0');
  expect(sockets[1].messages()).toContainEqual({type:'open',r:0,c:0,round_id:'r2'});
});

test('ranked cooldown is explicit and does not reopen a different round or navigate away',async()=>{
 const exit=jest.fn(); await mountSingle(exit,'battle_ranked');
 expect(by('a','new-game-btn')).toBeNull();
 await emit(sockets[0],{type:'rematch_rejected',round_id:'r1',reason:'ranked_cooldown',retry_after:120});
 expect(by('a','rematch-notice').textContent).toContain('game.rematchRankedCooldown');
 expect(exit).not.toHaveBeenCalled();
 await emit(sockets[0],{type:'rematch_rejected',round_id:'old',reason:'other'});
 expect(by('a','rematch-notice').textContent).toContain('game.rematchRankedCooldown');
});
