export interface RunContext {
  runId: string;
  attempt: number;
}

export interface TaskDefinition<Payload> {
  id: string;
  retry: { maxAttempts: number };
  run(payload: Payload, context: RunContext): Promise<void>;
}

export type CatchError = (error: unknown, context: RunContext) => { skipRetrying: boolean } | undefined;

const catchErrorHooks = new Map<string, CatchError>();

// Hooks run for every task's failed attempt, in the order they were registered.
export const registerCatchError = (name: string, hook: CatchError) => {
  catchErrorHooks.set(name, hook);
};

export const defineTask = <Payload>(task: TaskDefinition<Payload>) => task;

export const shouldRetry = (error: unknown, context: RunContext, task: TaskDefinition<never>) => {
  if (context.attempt >= task.retry.maxAttempts) return false;
  for (const hook of catchErrorHooks.values()) {
    if (hook(error, context)?.skipRetrying) return false;
  }
  return true;
};
