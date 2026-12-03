import { db } from "../db";
import { DispatchError, taskDispatcher } from "../jobs/task-dispatcher";
import { ConversionDispatchError } from "./conversion-errors";

// Every night, queues a conversion for each credit still waiting for one. It shares the
// key of dispatchCreditConversion, so a credit is converted once.
export async function scheduleNightlyConversions(night: string) {
  for (const credit of await db.credits.pendingConversion()) {
    await taskDispatcher
      .dispatch(
        "convert-incoming-credit",
        { creditId: credit.id },
        { idempotencyKey: `credit-conversion:${credit.id}`, concurrencyKey: credit.companyId, tags: [`night:${night}`] },
      )
      .catch((error: DispatchError) => {
        throw new ConversionDispatchError(credit.id, { cause: error });
      });
  }
}
