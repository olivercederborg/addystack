import type { PaymentAttempt } from "../db";
import { queueClient } from "../jobs/queue-client";

export class ReconciliationDispatchError extends Error {
  constructor(
    readonly attemptId: string,
    options: { cause: unknown },
  ) {
    super(`could not queue the reconciliation of payment attempt ${attemptId}`, options);
  }
}

// Fifteen minutes after a card payment attempt, queues its reconciliation, which charges
// or refunds the difference the card network settled.
export async function dispatchReconciliation(attempt: PaymentAttempt) {
  try {
    await queueClient.trigger(
      "reconcile-payment-attempt",
      { attemptId: attempt.id },
      { idempotencyKey: `reconcile:${attempt.id}`, delay: "15m" },
    );
  } catch (error) {
    throw new ReconciliationDispatchError(attempt.id, { cause: error });
  }
}
