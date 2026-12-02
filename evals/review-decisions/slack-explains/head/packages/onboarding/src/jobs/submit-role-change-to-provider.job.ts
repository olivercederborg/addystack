import { defineJob } from "../job-queue/define-job"
import { submitRoleChangeToProvider } from "../member-role-change/submit-role-change-to-provider.operation"
import { SubmitRoleChangePayload } from "./submit-role-change-to-provider.schemas"

/**
 * The queued job behind an Employee's Admin request. Runs queued or retrying when a deploy lands
 * decode their payload with the new deploy's schema.
 */
export const submitRoleChangeJob = defineJob({
  id: "submit-role-change-to-provider",
  schema: SubmitRoleChangePayload,
  retry: { maxAttempts: 5 },
  concurrencyKey: (payload) => payload.companyMemberId,
  run: (payload) =>
    submitRoleChangeToProvider({
      owner: { companyId: payload.companyId, companyMemberId: payload.companyMemberId },
      roleRequestedAt: payload.roleRequestedAt,
    }),
})

/** Queues the submission once the Employee saves their declaration. */
export const queueRoleChangeSubmission = (payload: SubmitRoleChangePayload) =>
  submitRoleChangeJob.trigger(payload, { idempotencyKey: `${payload.companyMemberId}:${payload.roleRequestedAt}` })
