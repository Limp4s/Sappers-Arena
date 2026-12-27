// Persistent, account-scoped onboarding status. Failed sync cannot reopen the tutorial.
const PREFIX = 'mg_guided_onboarding_v2:';
export const accountKey = (nickname) => String(nickname || '').trim().toLowerCase();
export const readOnboarding = (name) => {
  const account = accountKey(name);
  if (!account) return false;
  try { return localStorage.getItem(PREFIX + encodeURIComponent(account)) === '1'; } catch { return false; }
};
export const storeOnboarding = (name) => {
  const account = accountKey(name);
  if (!account) return;
  try { localStorage.setItem(PREFIX + encodeURIComponent(account), '1'); } catch {}
};
