import { queue } from "../queue"
import { registerAssignment } from "../registry/register-assignment"
import { RegisterPlotAssignmentPayload } from "./register-plot-assignment.schema"

/**
 * The queued job that registers an assignment with the city. Runs still queued or retrying when a
 * deploy lands parse their payload with the new deploy's schema.
 */
export const registerPlotAssignmentJob = queue.define({
  name: "register-plot-assignment",
  parse: (raw: unknown) => RegisterPlotAssignmentPayload.parse(raw),
  retries: 4,
  run: (payload, { registry }) => registerAssignment(registry, payload),
})
