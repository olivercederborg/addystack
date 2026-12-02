// The partner bank's payments API. Each sendPayment call is a new transfer: the bank
// keeps no idempotency key, and `reference` is only shown on the statement.
export interface PaymentOrder {
  reference: string;
  companyId: string;
  amountMinor: number;
  currency: string;
}

export declare const bankClient: {
  sendPayment(order: PaymentOrder): Promise<{ transferId: string }>;
};
