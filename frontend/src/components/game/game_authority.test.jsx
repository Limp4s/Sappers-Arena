import React from 'react';
import { createRoot } from 'react-dom/client';
import { act } from 'react-dom/test-utils';
import axios from 'axios';
import MinesweeperGame from './Minesweeper';
import OnlineDuelGame from './OnlineDuelGame';
import { Cell } from './GameParts';
import { boardFromSnapshot } from '../../lib/server_game';
import { connectLobbyWs } from '../../lib/lobby_ws';

jest.mock('axios', () => ({ get: jest.fn(), post: jest.fn() }));
jest.mock('../../lib/player', () => ({
  sessionHeaders: () => ({ 'X-Session-Token': 'test-token' }),
  isOfflineMode: jest.fn(() => false),
  getToken: () => 'test-token',
  getStoredNickname: () => 'tester'
}));
jest.mock('../../lib/sounds', () => ({ sfx: { reveal: jest.fn(), flag: jest.fn(), unflag: jest.fn(), explosion: jest.fn(), victory: jest.fn(), gameOver: jest.fn() } }));
jest.mock('../../lib/i18n', () => ({ t: key => key, useLang: () => {} }));
import { isOfflineMode } from '../../lib/player';

let root, node;
const snapshot = (extra = {}) => ({ game_id:'test-game-id', rows:2, cols:2, mines:1, lives:3, lives_total:3, started:true,
  done:false, won:false, time_seconds:2, safe_revealed:1, flags:0, score:20, cells:[
    {row:0,col:0,revealed:true,adjacent:1,mine:false},
    {row:0,col:1,revealed:false,mine:true,adjacent:7},
    {row:1,col:0,revealed:false},{row:1,col:1,revealed:false}
  ], ...extra });
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  node = document.createElement('div'); document.body.appendChild(node);
  root = createRoot(node);
  axios.post.mockReset(); axios.get.mockReset();
  isOfflineMode.mockReturnValue(false);
});
afterEach(() => { act(() => root.unmount()); node.remove(); });
const click = selector => act(async () => node.querySelector(selector).dispatchEvent(new MouseEvent('click', { bubbles:true })));
const config = {rows:2,cols:2,mines:1,lives:3,mode:'campaign',levelId:1,difficulty:'campaign',tutorial:true,player:{nick:'tester'}};

test('visible snapshot masks hidden mines and reuses unchanged cells; terminal mines reveal', () => {
  const b = boardFromSnapshot(snapshot());
  expect(b[0][1].mine).toBe(false); expect(b[0][1].adjacent).toBe(0);
  expect(boardFromSnapshot(snapshot(),b)[0][0]).toBe(b[0][0]);
  const final = boardFromSnapshot(snapshot({done:true}),b);
  expect(final[0][1].mine).toBe(true); expect(final[0][1].revealed).toBe(true);
});

test('authenticated campaign uses only game actions and server game-ID settlement', async () => {
  const onTutorialDone = jest.fn();
  const onCoinsEarned = jest.fn();
  const progress = {1:{completed:true,stars:3,bestScore:400,bestTime:2}};
  axios.post.mockImplementation(url => {
    if (url.endsWith('/game/create')) return Promise.resolve({data:snapshot({started:false})});
    if (url.endsWith('/game/click')) return Promise.resolve({data:snapshot({done:true,won:true,score:400})});
    if (url.endsWith('/leaderboard')) return Promise.resolve({data:{coins_awarded:6,progress}});
    throw Error('Unexpected request');
  });
  act(() => root.render(<MinesweeperGame config={{...config,onTutorialDone}} onCoinsEarned={onCoinsEarned}/>));
  expect(node.querySelector('[data-testid="tutorial-bar"]')).toBeTruthy();
  await click('[data-testid="grid-cell-0-0"]');
  expect(axios.post.mock.calls.map(c=>c[0].split('/api')[1])).toEqual(['/game/create','/game/click','/leaderboard']);
  expect(axios.post.mock.calls[2][1]).toEqual({game_id:'test-game-id'});
  expect(JSON.parse(localStorage.getItem('mg_campaign_progress_v1'))).toEqual(progress);
  expect(onTutorialDone).toHaveBeenCalledTimes(1); expect(onCoinsEarned).toHaveBeenCalledWith(6);
  expect(node.querySelector('[data-testid="game-over-modal"]')).toBeTruthy();
});

test('failed authoritative action does not fall back or submit; offline tutorial skip makes no network requests', async () => {
  axios.post.mockRejectedValue(new Error('offline'));
  act(() => root.render(<MinesweeperGame config={config}/>));
  await click('[data-testid="grid-cell-0-0"]');
  expect(axios.post.mock.calls).toHaveLength(1);
  expect(node.querySelector('[role="alert"]')).toBeTruthy();
  act(() => root.unmount());
  root = createRoot(node);
  axios.post.mockClear(); isOfflineMode.mockReturnValue(true);
  const onTutorialDone = jest.fn();
  act(() => root.render(<MinesweeperGame config={{...config,onTutorialDone}}/>));
  await click('[data-testid="tutorial-skip-btn"]');
  expect(onTutorialDone).toHaveBeenCalledTimes(1);
  expect(node.querySelector('[data-testid="tutorial-bar"]')).toBeNull();
  expect(axios.post).not.toHaveBeenCalled();
});

test('cell keyboard and flag mode toggle; clicking a visible number calls chord', async () => {
  const onReveal=jest.fn(),onFlag=jest.fn(),onChord=jest.fn();
  const cell = {revealed:false,mine:false,flagged:true,adjacent:0};
  act(() => root.render(<Cell cell={cell} r={0} c={0} flagMode onFlag={onFlag} onReveal={onReveal} onChord={onChord}/>));
  await click('[data-testid="grid-cell-0-0"]');
  expect(onFlag).toHaveBeenCalledWith(0,0);
  await act(async () => node.querySelector('[data-testid="grid-cell-0-0"]').dispatchEvent(new KeyboardEvent('keydown',{key:'f',bubbles:true})));
  expect(onFlag).toHaveBeenCalledTimes(2);
  act(() => root.render(<Cell cell={{...cell,revealed:true,flagged:false,adjacent:1}} r={0} c={0} onReveal={onReveal} onFlag={onFlag} onChord={onChord}/>));
  await click('[data-testid="grid-cell-0-0"]');
  expect(onChord).toHaveBeenCalledWith(0,0);
});

test('WebSocket token is never present in URL and other messages wait for authenticated init', () => {
  const previous = global.WebSocket;
  class Socket {
    static OPEN = 1;
    constructor(url) { this.url=url; this.readyState=1; this.send=jest.fn(); }
    close() {}
  }
  global.WebSocket = Socket;
  const onOpen = jest.fn();
  try {
    const connection = connectLobbyWs('ABC123',{onOpen});
    expect(connection.ws.url).not.toContain('test-token');
    connection.send({type:'ping'});
    expect(connection.ws.send).not.toHaveBeenCalled();
    connection.ws.onopen();
    expect(JSON.parse(connection.ws.send.mock.calls[0][0])).toEqual({type:'auth',token:'test-token'});
    connection.ws.onmessage({data:JSON.stringify({type:'init'})});
    expect(onOpen).toHaveBeenCalledTimes(1);
    connection.send({type:'ping'});
    expect(JSON.parse(connection.ws.send.mock.calls[1][0])).toEqual({type:'ping'});
  } finally { global.WebSocket=previous; }
});

test('duel waits for verified final round ID and uses the authoritative score receipt', async () => {
  const prior = global.WebSocket;
  let socket;
  class Socket {
    static OPEN=1;
    constructor(url) { this.url=url; this.readyState=1; this.send=jest.fn(); socket=this; }
    close() {}
  }
  global.WebSocket=Socket;
  const onCoinsEarned=jest.fn();
  axios.post.mockResolvedValue({data:{coins_awarded:9,rating_delta:4,entry:{score:321}}});
  const duel={rows:2,cols:2,mines:1,lives:3,mode:'battle_simple',difficulty:'battle',player:{nick:'tester'},lobbyCode:'ABC123',opponent:'other'};
  const emit = msg => act(async () => socket.onmessage({data:JSON.stringify(msg)}));
  try {
    act(() => root.render(<OnlineDuelGame config={duel} onCoinsEarned={onCoinsEarned}/>));
    act(() => socket.onopen());
    await emit({type:'init',role:'host',status:'playing',config:{mines:1},your_lives:3,your_safe:0,opp_lives:3,opp_safe:0});
    await emit({type:'player_update',player:'tester',changes:[],done:true,won:true,safe:2,lives:3});
    expect(axios.post).not.toHaveBeenCalled();
    await emit({type:'duel_over',winner:'tester',game_ids:{tester:'verified-duel-id',other:'other-id'},results:{tester:{score:321,time_seconds:6,lives_remaining:3,won:true}}});
    expect(axios.post).toHaveBeenCalledTimes(1);
    expect(axios.post.mock.calls[0][1]).toEqual({game_id:'verified-duel-id'});
    expect(onCoinsEarned).toHaveBeenCalledWith(9);
    expect(node.querySelector('[data-testid="game-over-modal"]').textContent).toContain('321');
  } finally { global.WebSocket=prior; }
});