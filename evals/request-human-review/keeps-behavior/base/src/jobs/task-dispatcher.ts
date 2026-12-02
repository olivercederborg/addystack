import { type BatchItem, QueueApiError, queueClient, type TriggerOptions } from "./queue-client";

// Dispatches a task through the queue client with the caller's arguments unchanged, so a
// failed dispatch is a DispatchError instead of whatever the client threw. The
// no-raw-dispatch lint rule sends every new dispatch here; the files in
// .lint/raw-dispatch-suppressions.json still call the client directly.
export class DispatchError extends Error {
  constructor(
    readonly taskId: string,
    readonly retryable: boolean,
    options: { cause: unknown },
  ) {
    super(`dispatch of ${taskId} failed`, options);
  }
}

// A 4xx won't pass on a retry, and an unkeyed start that got no answer may have queued a
// run already.
const retryable = (error: unknown, keyed: boolean) =>
  error instanceof QueueApiError && error.status !== undefined && error.status < 500 ? false : keyed;

export const taskDispatcher = {
  async dispatch(taskId: string, payload: unknown, options?: TriggerOptions) {
    try {
      return await queueClient.trigger(taskId, payload, options);
    } catch (error) {
      throw new DispatchError(taskId, retryable(error, Boolean(options?.idempotencyKey)), { cause: error });
    }
  },

  async batchDispatch(taskId: string, items: BatchItem[]) {
    try {
      return await queueClient.batchTrigger(taskId, items);
    } catch (error) {
      const keyed = items.every((item) => Boolean(item.options?.idempotencyKey));
      throw new DispatchError(taskId, retryable(error, keyed), { cause: error });
    }
  },
};
