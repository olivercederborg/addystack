import { db } from "../db";
import { queueClient } from "../jobs/queue-client";
import { defineTask } from "../jobs/run-task";

// Starts one card top-up for each line of a card network's receipt file, and mails each
// company the receipt for its line.
export const processTopUpFile = defineTask({
  id: "process-top-up-file",
  retry: { maxAttempts: 5 },
  async run(payload: { fileId: string }) {
    const lines = await db.topUpFiles.lines(payload.fileId);
    await queueClient.batchTrigger(
      "start-top-up",
      lines.map((line) => ({ payload: { line } })),
    );
    await queueClient.batchTrigger(
      "send-top-up-receipt-email",
      lines.map((line) => ({ payload: { companyId: line.companyId, amountMinor: line.amountMinor, currency: line.currency } })),
    );
  },
});
