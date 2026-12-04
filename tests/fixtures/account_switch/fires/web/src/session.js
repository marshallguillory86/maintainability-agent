export function signIn(account) { return localStorage.setItem('token', account); }
export function signOut() { return localStorage.removeItem('token'); }

