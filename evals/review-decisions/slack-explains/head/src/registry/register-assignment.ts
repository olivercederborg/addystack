import type { RegistryClient } from "./registry-client"

/**
 * Tells the city's allotment registry who holds a plot, so the city's public map and its yearly
 * plot fee follow the garden's list. The registry keeps every record it is sent: a revert of this
 * code doesn't take a registration back, and only the city can.
 * Tests use a fake registry; this hasn't run against the registry's test service yet.
 */
export async function registerAssignment(
  registry: RegistryClient,
  input: { gardenId: string; plotNumber: number; memberId: string; requestedAt: string },
) {
  const holder = await registry.findHolder(input.gardenId, input.plotNumber)
  if (holder?.memberId === input.memberId) return

  await registry.registerHolder({
    gardenId: input.gardenId,
    plotNumber: input.plotNumber,
    memberId: input.memberId,
  })
}
