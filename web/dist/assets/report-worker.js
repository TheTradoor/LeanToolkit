import { readPortable } from './portable.js';
self.onmessage = async ({ data }) => {
  try { self.postMessage({ id: data.id, result: await readPortable(data.text) }); }
  catch (error) { self.postMessage({ id: data.id, error: error instanceof Error ? error.message : 'Invalid report.' }); }
};
