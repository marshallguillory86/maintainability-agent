export const notes = indexedDB.open('notes');
export const highlights = localStorage;
export function save(note) { localStorage.setItem('notes', note); }

