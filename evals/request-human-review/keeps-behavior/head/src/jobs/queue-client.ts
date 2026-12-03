// The task queue's client. Every task this app runs is queued here. The queue keeps a
// trigger's idempotency key for 30 days and returns the existing run for a repeated key,
// whoever sends it.
export class QueueApiError extends Error {
  constructor(
    readonly status: number | undefined,
    message: string,
  ) {
    super(message);
  }
}

export interface TriggerOptions {
  idempotencyKey?: string;
  concurrencyKey?: string;
  delay?: string;
  tags?: string[];
}

export interface BatchItem {
  payload: unknown;
  options?: TriggerOptions;
}

export declare const queueClient: {
  trigger(taskId: string, payload: unknown, options?: TriggerOptions): Promise<{ runId: string }>;
  batchTrigger(taskId: string, items: BatchItem[]): Promise<{ runIds: string[] }>;
};
