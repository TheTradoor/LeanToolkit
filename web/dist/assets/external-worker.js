import { readExternal } from './external.js';
self.onmessage = async ({ data }) => {
  try { self.postMessage({ result: await readExternal(data.report, data.manifest) }); }
  catch (error) { self.postMessage({ error: error.message }); }
};
