import * as Effect from "effect/Effect"

import type { FetchedProviderUser, ProviderUserOwner } from "../provider-users/kyc-projection.types"

import { MemberRepository } from "../members/member.repository"
import { isRevokingProviderUserStatus, isVerifiedProviderUser } from "../provider-users/decide-provider-user-kyc"
import { findRequestedRole } from "./find-requested-role.operation"

/**
 * Promotes a Company Member to their requested role once their provider Users are clear and
 * verified, or marks the request failed once one is rejected, suspended or revoked.
 * @param fetched - The provider Users the KYC projection just saved from the provider's report.
 * @remarks Runs inside the KYC projection's transaction. No Owner, Admin or Operator acts here: the
 * provider's report alone promotes them.
 */
export const settleRoleChange = Effect.fn("settleRoleChange")(function* (
  owner: ProviderUserOwner,
  fetched: ReadonlyArray<FetchedProviderUser>,
) {
  const requested = yield* findRequestedRole(owner)
  if (requested === null || fetched.length === 0) return

  const members = yield* MemberRepository
  if (fetched.some(({ status }) => isRevokingProviderUserStatus(status))) {
    return yield* members.update({ memberId: owner.companyMemberId, data: { roleRequestFailedAt: new Date() } })
  }
  if (!fetched.every(isVerifiedProviderUser)) return

  yield* members.update({
    memberId: owner.companyMemberId,
    data: { role: requested.role, requestedRole: null, roleRequestedAt: null },
  })
  yield* Effect.logInfo("Promoted the Company Member to their requested role", {
    companyMemberId: owner.companyMemberId,
  })
})
