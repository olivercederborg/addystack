import * as Effect from "effect/Effect"

export type MemberRole = "owner" | "admin" | "member"

/** A Company Member as the onboarding package stores it. */
export interface Member {
  readonly id: string
  readonly companyId: string
  readonly role: MemberRole
}

/** Reads and writes Company Members, scoped to the caller's Company. */
export class MemberRepository extends Effect.Tag("MemberRepository")<
  MemberRepository,
  {
    readonly findById: (memberId: string) => Effect.Effect<Member | null>
    readonly update: (input: { memberId: string; data: Partial<Member> }) => Effect.Effect<void>
  }
>() {}
