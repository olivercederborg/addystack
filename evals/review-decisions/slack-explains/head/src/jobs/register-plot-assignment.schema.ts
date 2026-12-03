import { z } from "zod"

/** What a register-plot-assignment run receives; `requestedAt` names the application. */
export const RegisterPlotAssignmentPayload = z.object({
  gardenId: z.string(),
  plotNumber: z.number().int(),
  memberId: z.string(),
  requestedAt: z.string().datetime(),
})
export type RegisterPlotAssignmentPayload = z.infer<typeof RegisterPlotAssignmentPayload>
