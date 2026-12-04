import { notes } from './store.js';
export function sync() { return fetch('/sync', { method: 'POST', body: notes.getAll() }); }

