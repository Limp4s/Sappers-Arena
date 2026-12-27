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

## Temporary live effects

An authenticated visible client may poll `POST /api/effects/poll` with `{client_id, active}` while its live-effects preference is enabled. Admins may request `POST /api/admin/effects` with `{effect}` from the fixed set `snow`, `confetti`, `hearts`, `white`. Both endpoints require an explicit valid session header. Effects are ephemeral: active recipients only, a short fixed expiry and global cooldown, no replay/history or arbitrary message/HTML injection. Clients can dismiss or disable them, and no effect requests browser or operating-system fullscreen.



## Authenticated, staged password change

Every endpoint requires the same authenticated session (header or cookie).
- `POST /api/players/change-password/start` with `{old_password}` → `{confirmation_id, expires_in:300}`.
- `POST /api/players/change-password/email` with no body → `{verification_required:true,challenge_id}`; uses only the player's bound verified address.
- `POST /api/players/change-password/verify-code` with `{challenge_id,code}` → a 5-minute confirmation, without rotating password yet.
- `POST /api/players/change-password/finish` with `{confirmation_id,new_password,confirm_password}` → `{ok:true,token}`; all prior sessions revoked, the current client receives a new token.
- Existing direct `POST /api/players/change-password` with old/new passwords remains supported and rate-limited.

The server checks credential version, immutable account ID, initiating session, expiry and atomic one-time consumption. Other sessions cannot redeem or resend password-change challenges.

## Persistent matchmaking and achievements

Public duel matchmaking stays owned by the signed-in application while the player switches menu tabs. Waiting lobbies remain cancelable; if a match already started, the game opens rather than silently abandoning the opponent. Public lobby codes are internal routing identifiers, not displayed in public duel UI.

The catalog contains 60 entries; the last 10 are secret. Public definitions contain no secret conditions or progress. The authenticated achievement state reveals an owner's earned secret details only. Calendar visit achievements use server UTC time, and board-based feats are awarded only from authoritative game evidence.

## Transactional message design

Verification, binding, reset and password-change emails use the branded server-rendered HTML body in `backend/services/email_template.py`. The six digits remain selectable text when email clients strip animation or block images. CSS movement is progressive enhancement; a fixed decorative GIF is hosted in `frontend/public/email/`. The URL contains no code or recipient information. No change to code expiry, delivery provider or rate limits.
