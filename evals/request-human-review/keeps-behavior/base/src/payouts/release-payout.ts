import { legacyScheduler } from "../jobs/legacy-scheduler";
import { bankClient } from "../providers/bank-client";

export interface PayoutRelease {
  payoutId: string;
  companyId: string;
  amountMinor: number;
  currency: string;
}

// A held payout is released at its release time, by a transfer to the company's bank account.
export async function scheduleRelease(release: PayoutRelease, releaseAt: Date) {
  await legacyScheduler.schedule("release-payout", release, { key: `payout:${release.payoutId}`, runAt: releaseAt });
}

export async function releasePayoutNow(release: PayoutRelease) {
  await bankClient.sendPayment({
    reference: release.payoutId,
    companyId: release.companyId,
    amountMinor: release.amountMinor,
    currency: release.currency,
  });
}
