import type { MemberStore } from "./members"

/**
 * Marks a member lapsed when their yearly dues weren't renewed by the deadline. A lapsed member
 * stays on the member list and can renew until the season ends.
 * Their plot and their gate code are left as they are: the code still opens the garden gate
 * until someone changes it at the lock.
 */
export async function lapseMembership(members: MemberStore, memberId: string, today: string) {
  const member = await members.find(memberId)
  if (member === null || member.state !== "active" || member.duesPaidUntil >= today) return

  await members.update(memberId, { state: "lapsed" })
}
