import { env } from 'cloudflare:workers';
import { status } from '../../../../live/api.mjs';
export async function GET() { return status(env.DB); }
