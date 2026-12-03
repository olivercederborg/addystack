export type MembershipState = "active" | "lapsed" | "left"

/** A garden member, as the app stores them. */
export interface Member {
  id: string
  gardenId: string
  state: MembershipState
  plotNumber: number | null
  gateCode: string | null
  duesPaidUntil: string
}

export interface MemberStore {
  find(memberId: string): Promise<Member | null>
  update(memberId: string, change: Partial<Member>): Promise<void>
}
