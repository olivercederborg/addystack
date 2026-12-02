import type { KycChange, KycFacts, ProviderUserState } from "./kyc-projection.types"

/**
 * Decides a Company Member's KYC Profile writes from their payments-provider logins
 * ("provider Users") and Company readiness.
 * @remarks A ready Company grants acceptance once every deciding provider User is `clear` with
 * KYC `kyc_not_required` or `verified`; any `rejected`, `suspended` or `revoked` one revokes it.
 */
export function decideProviderUserKyc(facts: KycFacts) {
  const users = facts.providerUsers.map(({ status, kycStatus }) => ({
    status: status.toLowerCase(),
    kycStatus: kycStatus?.toLowerCase() ?? null,
  }))
  const isAcceptable =
    facts.isCompanyReady && users.length > 0 && users.every((user) => isVerifiedProviderUser(user))
  if (users.some(({ status }) => REVOKING_STATUSES.includes(status))) {
    return { acceptance: facts.kycAcceptedAt === null ? "Keep" : "Revoke" } satisfies KycChange
  }

  return { acceptance: facts.kycAcceptedAt === null && isAcceptable ? "Grant" : "Keep" } satisfies KycChange
}

const ACCEPTED_KYC_STATUSES = ["kyc_not_required", "verified"]
const REVOKING_STATUSES = ["rejected", "suspended", "revoked"]

/** Whether a provider User status revokes acceptance, whatever the provider's casing. */
export function isRevokingProviderUserStatus(status: string) {
  return REVOKING_STATUSES.includes(status.toLowerCase())
}

/**
 * Whether a provider User is `clear` with KYC `kyc_not_required` or `verified`, as every deciding
 * provider User must be before a ready Company accepts KYC, and before a requested role is granted.
 * The provider reports `kyc_not_required` when it decided the login needs no identity check of its
 * own, so no biometric check ran for it.
 */
export function isVerifiedProviderUser({ status, kycStatus }: ProviderUserState) {
  return (
    status.toLowerCase() === "clear" &&
    kycStatus !== null &&
    ACCEPTED_KYC_STATUSES.includes(kycStatus.toLowerCase())
  )
}
