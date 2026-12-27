import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import AchievementsModal from './AchievementsModal';
import PlayerProfileModal from './PlayerProfileModal';
import AchievementBanner from '../ui/AchievementBanner';
import ShopView from '../views/ShopView';
import { achievementRows } from '../ui/AchievementCatalog';
import { fetchAchievementDefs, fetchMyAchievements, fetchPlayerAchievements, fetchPlayer, getStoredNickname, purchaseItem, emitNewUnlocked } from '../../lib/player';

jest.mock('axios', () => ({ get: jest.fn() }));
jest.mock('../../lib/player', () => ({
  fetchAchievementDefs: jest.fn(), fetchMyAchievements: jest.fn(), fetchPlayerAchievements: jest.fn(),
  getStoredNickname: jest.fn(() => 'tester'), isOwnerNick: () => false,
  fetchPlayer: jest.fn(), sendFriendRequest: jest.fn(), removeFriend: jest.fn(),
  purchaseItem: jest.fn(), emitNewUnlocked: jest.fn(), isOfflineMode: () => false
}));
jest.mock('../../lib/i18n', () => ({ t: key => key, useLang: () => {}, getLang: () => 'en' }));

const defs = { achievements: [
  { id: 'games_10', target: 10, title: 'Ten' },
  { id: 'flags_1', target: 1 }, { id: 'speed_win_10', target: 0 },
  { id: 'wins_1', target: 1 }, { id: 'games_50', target: 50 }
]};
const state = { unlocked: {flags_1:123, unknown:123}, progress: {games_10:4, flags_1:0, speed_win_10:0, wins_1:0}, unlocked_count: 81 };
let node, root;
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true;
  jest.clearAllMocks(); localStorage.clear(); sessionStorage.clear();
  getStoredNickname.mockReturnValue('tester');
  fetchAchievementDefs.mockResolvedValue(defs);
  fetchMyAchievements.mockResolvedValue(state);
  fetchPlayerAchievements.mockResolvedValue(state);
  fetchPlayer.mockResolvedValue({ nickname:'other', rating:100 });
  axios.get.mockResolvedValue({data:[]});
  node = document.createElement('div'); document.body.appendChild(node);
  root = createRoot(node);
});
afterEach(() => { act(() => root.unmount()); node.remove(); jest.useRealTimers(); });
const click = selector => act(async () => node.querySelector(selector).dispatchEvent(new MouseEvent('click', { bubbles:true })));
const find = id => node.querySelector('[data-testid="achievement-' + id + '"]');
const bar = id => find(id)?.querySelector('[role="progressbar"]');

test('catalog clamps numeric progress and preserves missing, zero, one-off and unlocked distinctions', () => {
  const rows = achievementRows(defs,{ ...state, progress:{...state.progress,games_10:999,wins_1:-3} });
  expect(rows.map(row => [row.id,row.value,row.percent])).toEqual([
    ['games_10',10,100], ['flags_1',1,100], ['speed_win_10',null,null], ['wins_1',0,0], ['games_50',null,null]
  ]);
});
test('own modal shows authoritative count and progress and retries failed API instead of showing zero', async () => {
  fetchMyAchievements.mockResolvedValueOnce({offline:true, unlocked:{}, unlocked_count:0});
  await act(async () => root.render(<AchievementsModal open onClose={() => {}}/>));
  expect(node.querySelector('[role="alert"]')).toBeTruthy();
  expect(node.querySelector('[data-testid="achievement-count"]')).toBeNull();
  await click('[role="alert"] button');
  expect(node.querySelector('[data-testid="achievement-count"]').textContent).toBe('1/5');
  expect(bar('games_10').getAttribute('aria-valuenow')).toBe('4');
  expect(bar('flags_1').getAttribute('aria-valuenow')).toBe('1');
  expect(bar('wins_1').getAttribute('aria-valuenow')).toBe('0');
  expect(bar('speed_win_10')).toBeNull();
  expect(bar('games_50')).toBeNull();
  expect(find('games_50').textContent).toContain('—/50');
});
test('public player profile renders the same progress and retries only achievements on error', async () => {
  fetchPlayerAchievements.mockRejectedValueOnce(new Error('network'));
  await act(async () => root.render(<PlayerProfileModal nickname="other" onClose={() => {}}/>));
  expect(node.querySelector('[role="alert"]')).toBeTruthy();
  await click('[role="alert"] button');
  expect(fetchPlayer).toHaveBeenCalledTimes(1);
  expect(fetchPlayerAchievements).toHaveBeenCalledWith('other');
  expect(bar('games_10').getAttribute('aria-valuenow')).toBe('4');
  expect(node.querySelector('[data-testid="achievement-count"]').textContent).toBe('1/5');
});
test('duplicate receipts show only one shared banner and retain pending achievements when hosts remount', async () => {
  jest.useFakeTimers();
  getStoredNickname.mockReturnValue('toast-user');
  const done=jest.fn();
  const banners=items => <><AchievementBanner key="a" items={items} onDone={done}/><AchievementBanner key="b" items={items} onDone={done}/></>;
  await act(async () => root.render(banners(['games_1','games_1','wins_1'])));
  expect(node.querySelectorAll('[data-testid="achievement-banner"]')).toHaveLength(1);
  expect(node.querySelector('[data-testid="achievement-banner"]').textContent).toContain('games_1');
  act(() => jest.advanceTimersByTime(2600));
  expect(node.querySelector('[data-testid="achievement-banner"]').textContent).toContain('wins_1');
  act(() => jest.advanceTimersByTime(2600));
  expect(node.querySelector('[data-testid="achievement-banner"]')).toBeNull();
  await act(async () => root.render(<AchievementBanner key="c" items={['games_1','wins_1']} onDone={done}/>));
  expect(node.querySelector('[data-testid="achievement-banner"]')).toBeNull();
  getStoredNickname.mockReturnValue('different-toast-user');
  await act(async () => root.render(<AchievementBanner key="c" items={['games_1']} onDone={done}/>));
  expect(node.querySelector('[data-testid="achievement-banner"]')).toBeTruthy();
});
test('successful shop purchase dispatches only server-confirmed achievement IDs', async () => {
  axios.get.mockResolvedValue({data:[{id:'mine_cat',name:'Cat',category:'mine',price:1}]});
  purchaseItem.mockResolvedValue({player:{coins:99,owned_items:['mine_cat']},new_unlocked:['collect_mines_all']});
  const update=jest.fn();
  await act(async () => root.render(<ShopView player={{nick:'tester',coins:100,owned_items:[]}} onPlayerUpdate={update}/>));
  await click('[data-testid="shop-buy-mine_cat"]');
  expect(purchaseItem).toHaveBeenCalledWith('mine_cat');
  expect(emitNewUnlocked).toHaveBeenCalledWith(['collect_mines_all']);
  expect(update).toHaveBeenCalledWith({coins:99,owned_items:['mine_cat']});
});


test('secret achievements remain at bottom, never show locked clues or bars, and reveal earned owner metadata only', async () => {
  const hidden = [
    { id: 'secret_01', secret:true, target:999, title:'LEAKED DEF TITLE', desc:'LEAKED DEF CONDITION' },
    { id: 'secret_02', secret:true, target:0 },
  ];
  fetchAchievementDefs.mockResolvedValue({ achievements: [hidden[0], ...defs.achievements, hidden[1]] });
  fetchMyAchievements.mockResolvedValue({
    ...state, unlocked:{...state.unlocked,secret_02:100},
    progress:{...state.progress,secret_01:999},
    revealed:{
      secret_01:{en:{title:'LEAKED STATE TITLE',condition:'LEAKED STATE CLUE'}},
      secret_02:{en:{title:'Earned title',condition:'Earned clue'}},
    }
  });
  await act(async () => root.render(<AchievementsModal open onClose={() => {}}/>));
  const order=[...node.querySelectorAll('article[data-testid^="achievement-"]')].map(e=>e.dataset.testid);
  expect(order.slice(-2)).toEqual(['achievement-secret_01','achievement-secret_02']);
  expect(find('secret_01').textContent).toContain('achievements.secretTitle');
  expect(find('secret_01').textContent).not.toContain('LEAKED');
  expect(bar('secret_01')).toBeNull();
  expect(find('secret_02').textContent).toContain('Earned title');
  expect(find('secret_02').textContent).toContain('Earned clue');
  expect(node.querySelector('[data-testid="achievement-count"]').textContent).toBe('2/7');
});

test('secret achievement toast is generic and never prints opaque ID', async () => {
  getStoredNickname.mockReturnValue('secret-toast-test');
  await act(async ()=>root.render(<AchievementBanner items={['secret_01']} onDone={()=>{}}/>));
  const banner=node.querySelector('[data-testid="achievement-banner"]');
  expect(banner.textContent).toContain('achievements.secretTitle');
  expect(banner.textContent).not.toContain('secret_01');
});
