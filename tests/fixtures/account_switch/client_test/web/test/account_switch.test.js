import { notes, save } from '../src/store.js';
import { sync } from '../src/sync.js';
test('device changes account without sharing notes', async () => {
  const accountA = 'A';
  const accountB = 'B';
  signOut();
  signIn(accountA);
  save('A note');
  signOut();
  signIn(accountB);
  expect(notes.getAll()).toEqual([]);
  expect(await sync()).toHaveBody([]);
});

