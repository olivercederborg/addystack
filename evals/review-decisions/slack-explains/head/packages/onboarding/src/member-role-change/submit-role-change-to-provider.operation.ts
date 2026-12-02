import * as Effect from "effect/Effect"

import type { ProviderUserOwner } from "../provider-users/kyc-projection.types"

import { ProviderOnboardingService } from "../provider-client/provider-onboarding.service"
import { failRoleChange } from "./fail-role-change.operation"
import { findRequestedRole } from "./find-requested-role.operation"

/**
 * Sends an Employee's requested Admin role to the payments provider: saves their sub-account again,
 * creates their edit provider User beside the sub-account's default one, and starts its biometric KYC.
 * @param roleRequestedAt - When they requested the role, as an ISO timestamp; it names the request.
 * @remarks Does nothing once that request is gone, failed, or replaced by a newer one. The provider
 * keeps what it was sent: a revert of this code doesn't remove the edit User or its KYC submission.
 * Tests use a mocked provider; it hasn't run against the provider's sandbox yet.
 */
export const submitRoleChangeToProvider = Effect.fn("submitRoleChangeToProvider")(function* ({
  owner,
  roleRequestedAt,
}: {
  readonly owner: ProviderUserOwner
  readonly roleRequestedAt: string
}) {
  const requested = yield* findRequestedRole(owner)
  if (requested === null || requested.requestedAt !== roleRequestedAt || requested.failed) {
    return yield* Effect.logInfo("Skipped a role change submission whose request is gone", {
      companyMemberId: owner.companyMemberId,
    })
  }

  const provider = yield* ProviderOnboardingService
  yield* provider.saveSubAccount({ providerIndividualId: requested.providerIndividualId })
  const editUser = yield* provider.createUser({
    providerIndividualId: requested.providerIndividualId,
    access: "edit",
  })
  yield* provider.submitKyc({ userId: editUser.id }).pipe(
    Effect.tapError(() => failRoleChange({ owner, roleRequestedAt })),
  )
})
