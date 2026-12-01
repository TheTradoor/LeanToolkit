import { env } from 'cloudflare:workers';
import { evidence } from '../../../../../live/api.mjs';
export async function GET(_request:Request,{params}:{params:Promise<{id:string}>}) { return evidence(env.DB,(await params).id); }
