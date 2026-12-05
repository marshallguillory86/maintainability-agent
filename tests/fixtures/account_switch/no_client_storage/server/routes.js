export function signIn(req) { return { token: req.body.token }; }
export function signOut(req) { return { ok: true }; }
export function notes(req) { return readNotes(req.user); }

