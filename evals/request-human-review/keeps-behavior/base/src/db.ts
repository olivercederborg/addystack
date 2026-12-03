export interface Credit { id: string; companyId: string }
export interface PaymentAttempt { id: string; companyId: string }
export interface TopUpLine { companyId: string; debitReference: string; amountMinor: number; currency: string }
export interface ScheduledJob { key: string; name: string; payload: unknown; runAt: Date }

export declare const db: {
  credits: { pendingConversion(): Promise<Credit[]> };
  topUpFiles: { lines(fileId: string): Promise<TopUpLine[]> };
  scheduledJobs: {
    insertIfAbsent(job: ScheduledJob): Promise<void>;
    claimDue(now: Date): Promise<ScheduledJob[]>;
  };
};
