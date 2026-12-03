import { DispatchError, taskDispatcher } from "../jobs/task-dispatcher";
import { defineTask } from "../jobs/run-task";
import { bankClient } from "../providers/bank-client";

export interface PayoutRelease {
  payoutId: string;
  companyId: string;
  amountMinor: number;
  currency: string;
}

export class PayoutDispatchError extends Error {
  constructor(
    readonly payoutId: string,
    options: { cause: unknown },
  ) {
    super(`could not schedule the release of payout ${payoutId}`, options);
  }
}

// A held payout is released at its release time, by a transfer to the company's bank account.
export async function scheduleRelease(release: PayoutRelease, releaseAt: Date) {
  await taskDispatcher
    .dispatch("release-payout", release, { idempotencyKey: `payout:${release.payoutId}`, delay: releaseAt.toISOString() })
    .catch((error: DispatchError) => {
      throw new PayoutDispatchError(release.payoutId, { cause: error });
    });
}

export async function releasePayoutNow(release: PayoutRelease) {
  await bankClient.sendPayment({
    reference: release.payoutId,
    companyId: release.companyId,
    amountMinor: release.amountMinor,
    currency: release.currency,
  });
}

export const releasePayout = defineTask({
  id: "release-payout",
  retry: { maxAttempts: 3 },
  run: releasePayoutNow,
});
