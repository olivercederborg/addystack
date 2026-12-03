import { db, type TopUpLine } from "../db";
import { defineTask } from "../jobs/run-task";
import { taskDispatcher } from "../jobs/task-dispatcher";

// Each line's key within one run: its debit reference and how many equal lines came before
// it, so a retried attempt gets back the runs its first attempt started, and two equal lines
// in one file stay apart.
const lineKeys = (runId: string, lines: TopUpLine[]) => {
  const seen = new Map<string, number>();
  return lines.map((line) => {
    const occurrence = seen.get(line.debitReference) ?? 0;
    seen.set(line.debitReference, occurrence + 1);
    return `${runId}:${line.debitReference}:${occurrence}`;
  });
};

// Starts one card top-up for each line of a card network's receipt file, and mails each
// company the receipt for its line.
export const processTopUpFile = defineTask({
  id: "process-top-up-file",
  retry: { maxAttempts: 5 },
  async run(payload: { fileId: string }, context) {
    const lines = await db.topUpFiles.lines(payload.fileId);
    const keys = lineKeys(context.runId, lines);
    await taskDispatcher.batchDispatch(
      "start-top-up",
      lines.map((line, index) => ({ payload: { line }, options: { idempotencyKey: `top-up:${keys[index]}` } })),
    );
    await taskDispatcher.batchDispatch(
      "send-top-up-receipt-email",
      lines.map((line, index) => ({
        payload: { companyId: line.companyId, amountMinor: line.amountMinor, currency: line.currency },
        options: { idempotencyKey: `top-up-receipt:${keys[index]}` },
      })),
    );
  },
});
