import type { MemberStore } from "../members/members"
import { assignsPlot, parseRegistryStatus } from "../registry/registry-status"

/**
 * Hands a member the plot they applied for once the city's registry answers their application.
 * No garden coordinator approves it: the registry's answer alone assigns the plot and a gate code.
 */
export async function assignPlot(
  members: MemberStore,
  input: { memberId: string; plotNumber: number; registryStatus: string; newGateCode: string },
) {
  const status = parseRegistryStatus(input.registryStatus)
  if (status === null || !assignsPlot(status)) return

  await members.update(input.memberId, { plotNumber: input.plotNumber, gateCode: input.newGateCode })
}
