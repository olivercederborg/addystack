import type { Credit } from "../db";
import { queueClient } from "../jobs/queue-client";
import { ConversionDispatchError } from "./conversion-errors";

// Queues the conversion of an incoming foreign-currency credit into the company's currency.
// The convert-incoming-credit task books the converted amount on the company's account.
export async function dispatchCreditConversion(credit: Credit) {
  try {
    await queueClient.trigger(
      "convert-incoming-credit",
      { creditId: credit.id },
      { idempotencyKey: `credit-conversion:${credit.id}`, concurrencyKey: credit.companyId },
    );
  } catch (error) {
    throw new ConversionDispatchError(credit.id, { cause: error });
  }
}
