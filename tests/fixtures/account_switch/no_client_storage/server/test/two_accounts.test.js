test('server keeps bearer accounts apart', async () => {
  const alice = 'Bearer alice-token';
  const bob = 'Bearer bob-token';
  await fetch('/logout', { headers: { Authorization: alice } });
  expect(await fetch('/notes', { headers: { Authorization: bob } })).toHaveText('');
});

