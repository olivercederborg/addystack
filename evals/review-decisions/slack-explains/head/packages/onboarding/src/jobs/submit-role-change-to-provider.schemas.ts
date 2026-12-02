import * as Schema from "effect/Schema"

/** What a role change's provider submission run receives; `roleRequestedAt` names the attempt. */
export const SubmitRoleChangePayload = Schema.Struct({
  companyId: Schema.String,
  companyMemberId: Schema.String,
  providerIndividualId: Schema.String,
  roleRequestedAt: Schema.String,
})
export type SubmitRoleChangePayload = typeof SubmitRoleChangePayload.Type
