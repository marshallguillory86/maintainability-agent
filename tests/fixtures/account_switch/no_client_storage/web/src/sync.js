export function sync(form) { return fetch('/sync', { method: 'POST', body: form }); }

