# Sappers Arena: authoritative game API

All endpoints are relative to the backend host. HTTP authentication uses the current session header (`X-Session-Token`) or the server-issued session cookie. Session expiry is checked server-side.

## Campaign, classic and custom games

1. POST `/api/game/create` with the selected mode and allowed options. Campaign requires a valid unlocked `level_id`; classic selects an official difficulty preset; custom supplies permitted dimensions and modifiers.
2. POST `/api/game/click` with `game_id`, row, column and action (`open`, `flag`, `chord`). The server validates ownership, coordinates, flags, and terminal state; the response is a visible board snapshot, never a secret mine map or seed mid-game.
3. On terminal state the server settles the verified result. POST `/api/leaderboard` or `/api/campaign/level_result` with that completed `game_id` to retrieve its idempotent settlement. Never submit arbitrary score, time, lives, coins or rating from the client.

Campaign unlocks and rewards come from server data. Offline/practice runs remain local and cannot be submitted as verified results.

## Online / friend duels

- Lobby creation/join/start/cancel uses the authenticated REST API.
- Connect to `/api/ws/lobbies/{code}` and authenticate using the first WebSocket message; do not put the session token in the URL.
- The server sends only authorized visible board snapshots and round updates. Completed server rounds yield a game ID receipt for each player. Lobby result/progress endpoints expose server-derived results, not client declarations.
- A completed result is idempotent. This prevents the same receipt from adding coins, rating or achievements twice.

## Deployment and migration

Update frontend and backend together: old clients that submit arbitrary results are intentionally no longer compatible. Test against a dedicated staging database before replacing production. The old public emergency administrator password endpoint is removed. Use the operator-only admin CLI for rotation.

Active WebSocket rounds are still process-local: a server restart may interrupt unfinished online matches. Receipts stay in server data so repeating settlement does not duplicate rewards; long-running deployments should monitor and safely manage receipt retention. Real MongoDB integration and independent-player testing should happen before public rollout.
