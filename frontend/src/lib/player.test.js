import axios from 'axios';
import { saveSession, isAdmin, isOwner, fetchMe, registerNick, registerOfflinePractice, loginNick, validatePassword, getToken } from './player';

jest.mock('axios', () => ({ defaults: {}, get: jest.fn(), post: jest.fn() }));

beforeEach(() => {
  localStorage.clear();
  jest.clearAllMocks();
});

test('roles come from server responses, not a reserved nickname or offline token', () => {
  saveSession('limp4', 'offline-local', true);
  expect(isAdmin()).toBe(false);
  expect(isOwner()).toBe(false);
  saveSession('limp4', 'real-token', false);
  expect(isAdmin()).toBe(false);
  saveSession('admin-example', 'real-token', true);
  expect(isAdmin()).toBe(true);
});

test('an expired or failing online session never becomes a fake offline profile', async () => {
  saveSession('some-user', 'real-token', false);
  const failure = { response: { status: 401 } };
  axios.get.mockRejectedValueOnce(failure);
  await expect(fetchMe()).rejects.toEqual(failure);
  axios.get.mockResolvedValueOnce({ data: { nickname: 'some-user', is_admin: false } });
  await expect(fetchMe()).resolves.toMatchObject({ is_admin: false });
});

test('offline registration cannot create the reserved owner account', async () => {
  await expect(registerOfflinePractice('limp4', 'test-local-password')).rejects.toThrow('Owner callsign is reserved');
  expect(getToken()).toBe('');
});

test('new password policy matches the server', () => {
  expect(validatePassword('short')).not.toBeNull();
  expect(validatePassword('eight888')).toBeNull();
});

test('email registration does not silently create an offline session on network failure', async () => {
  axios.post.mockRejectedValueOnce(new Error('network unavailable'));
  await expect(registerNick('test-person', 'strong-password', 'test@example.invalid')).rejects.toThrow('network');
  expect(getToken()).toBe('');
  expect(localStorage.getItem('mg_local_users')).toBeNull();
});

test('email login persists canonical nickname rather than email address', async () => {
  axios.post.mockResolvedValueOnce({data:{player:{nickname:'CanonicalNick',is_admin:false},token:'valid-token'}});
  await loginNick('person@example.invalid','strong-password');
  expect(axios.post.mock.calls[0][1]).toEqual({email:'person@example.invalid',password:'strong-password'});
  expect(localStorage.getItem('mg_player')).toBe('CanonicalNick');
  expect(JSON.stringify(localStorage)).not.toContain('person@example.invalid');
});