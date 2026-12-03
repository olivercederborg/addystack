/**
 * Statuses the city's allotment registry reports for an application, lower-cased.
 * `approved` means the applicant reached the top of the waitlist and passed the registry's
 * residency check.
 */
export const REGISTRY_STATUSES = ["pending", "approved", "waitlist_exempt", "refused"] as const
export type RegistryStatus = (typeof REGISTRY_STATUSES)[number]

export function parseRegistryStatus(raw: string): RegistryStatus | null {
  const status = raw.trim().toLowerCase()
  return (REGISTRY_STATUSES as readonly string[]).includes(status) ? (status as RegistryStatus) : null
}

/**
 * Statuses that let the garden hand over a plot. The registry reports `waitlist_exempt` for an
 * applicant the city lets skip the waitlist, such as a school or an accessibility plot; it runs no
 * residency check for them.
 */
const ASSIGNING_STATUSES: readonly RegistryStatus[] = ["approved", "waitlist_exempt"]

export function assignsPlot(status: RegistryStatus) {
  return ASSIGNING_STATUSES.includes(status)
}
