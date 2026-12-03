import { db } from "../db";

// The scheduler this app used before the task queue. It stores each job as a
// scheduled_jobs row, deduped on `key` in that table, and src/workers/legacy-worker.ts
// runs each row once it is due.
export const legacyScheduler = {
  async schedule(name: string, payload: unknown, options: { key: string; runAt: Date }) {
    await db.scheduledJobs.insertIfAbsent({ key: options.key, name, payload, runAt: options.runAt });
  },
};
