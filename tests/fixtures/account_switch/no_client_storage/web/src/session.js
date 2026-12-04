export function signIn(account) { return fetch('/signin', { body: account }); }
export function signOut() { return fetch('/logout'); }

