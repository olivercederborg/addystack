import * as Effect from "effect/Effect"

import type { ProviderUserOwner } from "../provider-users/kyc-projection.types"

import { MemberRepository } from "../members/member.repository"
import { RoleChangeRefused } from "./role-change.errors"
import { lockRoleChangeMember } from "./lock-role-change-member.operation"

/**
 * Cancels a Company Member's pending or failed requested role, keeping their current role.
 * @remarks An Employee's request creates an edit provider User for them before the provider checks
 * their identity. Cancelling clears the request only: that edit provider User stays as it is, so
 * the cancelled Employee keeps edit access at the provider. Fails with `RoleChangeRefused`
 * (`NoPendingRoleChange`) when they request no role.
 */
export const cancelRoleChange = Effect.fn("cancelRoleChange")(function* (owner: ProviderUserOwner) {
  const members = yield* MemberRepository
  const member = yield* lockRoleChangeMember(owner)
  if (member.requestedRole === null) {
    return yield* new RoleChangeRefused({ reason: "NoPendingRoleChange" })
  }

  yield* members.update({
    memberId: owner.companyMemberId,
    data: { requestedRole: null, roleRequestedAt: null, roleRequestFailedAt: null },
  })
})
