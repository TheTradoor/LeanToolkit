import { env } from 'cloudflare:workers';
import { ingest } from '../../../../live/api.mjs';
export async function POST(request: Request) { return ingest(request,env.DB,Date.now(),env.LIVE_INGEST_KEY); }
