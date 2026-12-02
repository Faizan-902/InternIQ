import { validCronAuthorization } from '../../../../server/retentionPolicy';
import { purgeExpiredSessions } from '../../../../server/retention';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';
export const maxDuration = 60;
const headers = { 'Cache-Control': 'private, no-store' };

// https://vercel.com/docs/schedules/cron-jobs/manage-cron-jobs
export async function GET(request: Request) {
  if (!validCronAuthorization(request.headers.get('authorization'), process.env.CRON_SECRET)) {
    return Response.json({ detail: 'Unauthorized' }, { status: 401, headers });
  }
  try {
    const counts = await purgeExpiredSessions();
    return Response.json(counts, { status: counts.failed || counts.deferred || counts.hasMore ? 503 : 200, headers });
  } catch {
    return Response.json({ detail: 'Session cleanup is incomplete; retry is required.' }, { status: 503, headers });
  }
}
