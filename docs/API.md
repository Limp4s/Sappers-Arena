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


## Email authentication API

- `GET /api/auth/config` → `{email_enabled, email_required}`.
- `POST /api/players/register`: `{nickname,password,email?}`. With configured Brevo → `{verification_required:true, challenge_id}` (account not created yet). Without email configuration → legacy `{player,token}`.
- `POST /api/players/login`: `{nickname,password}` or `{email,password}`. A nickname field containing an email is also accepted. Unverified addresses cannot authenticate.
- `POST /api/players/verify-email`: `{challenge_id,code}` → registered `{player,token,verified:true}` or bound account `{player,verified:true}`. Binding requires the current authenticated session.
- `POST /api/players/email/bind`: authenticated `{email,password}` → `{verification_required:true,challenge_id}`. Only accounts without a verified email may bind an address.
- `POST /api/players/resend-code`: `{challenge_id}` → generic `{ok:true}`.
- `POST /api/players/password/forgot`: `{email}` → generic `{ok:true,challenge_id}`, including unknown accounts; no membership signal.
- `POST /api/players/password/reset`: `{challenge_id,code,new_password}` → `{ok:true}`; revokes prior sessions.
- Account response and authenticated `GET /api/me` include own verified `email` and `email_verified`. Public, friend and ranked responses never expose these fields.

Challenge IDs are opaque and code values must be exactly six decimal digits. The server validates expiry, attempt count, account identity and one-time use.
