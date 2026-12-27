import axios from 'axios';
import { sessionHeaders } from './player';
import { createEmptyBoard } from './game';

const base = process.env.REACT_APP_BACKEND_URL || ((typeof window !== 'undefined' && ['localhost', '127.0.0.1'].includes(window.location.hostname)) ? 'http://localhost:8000' : 'https://Sappers-Arena-backend.onrender.com');
const API = base + '/api';
const options = () => ({ headers: sessionHeaders(), timeout: 20000 });

export async function createServerGame(config) {
  const { mode, difficulty, rows, cols, mines, lives, levelId } = config;
  return (await axios.post(API + '/game/create', {
    mode, difficulty, rows, cols, mines, lives, level_id: levelId ?? null,
    random_mode: Boolean(config.random_mode), narc: Boolean(config.narc), no_flags: Boolean(config.no_flags),
  }, options())).data;
}
export async function serverGameAction(gameId, action, row, col) {
  return (await axios.post(API + '/game/click', {
    game_id: gameId, action, row, col,
  }, options())).data;
}
export async function settleServerGame(gameId) {
  if (!gameId) throw new Error('Missing game ID');
  return (await axios.post(API + '/leaderboard', { game_id: gameId }, options())).data;
}

// Hidden cells never gain a mine bit from the server until revealed or a round ends.
export function boardFromSnapshot(snapshot, previous) {
  const board = createEmptyBoard(snapshot.rows, snapshot.cols);
  for (const cell of snapshot.cells || []) {
    const { row, col } = cell;
    if (!board[row]?.[col]) continue;
    const updated = {
      revealed: Boolean(cell.revealed || (snapshot.done && cell.mine)),
      flagged: Boolean(cell.flagged),
      adjacent: cell.revealed ? Number(cell.adjacent ?? cell.adj ?? 0) : 0,
      exploded: Boolean(cell.exploded),
      mine: Boolean((cell.revealed || snapshot.done) && cell.mine),
    };
    const prior = previous?.[row]?.[col];
    board[row][col] = prior && Object.keys(updated).every(key => updated[key] === prior[key]) ? prior : updated;
  }
  return board;
}
