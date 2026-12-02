import { db } from "../db";
import { releasePayoutNow } from "../payouts/release-payout";

const handlers: Record<string, (payload: never) => Promise<void>> = {
  "release-payout": releasePayoutNow,
};

// Runs every minute and starts each due scheduled_jobs row once.
export async function runDueJobs(now = new Date()) {
  for (const job of await db.scheduledJobs.claimDue(now)) {
    await handlers[job.name](job.payload as never);
  }
}
