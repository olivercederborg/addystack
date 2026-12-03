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
