import { feeFor } from "@example/payments";

export interface OrderLine {
  amountMinor: number;
  quantity: number;
}

export function orderTotal(lines: OrderLine[]) {
  // add up each line
  let total = 0;
  for (const line of lines) total += line.amountMinor * line.quantity;
  // the fee is charged once per order, see EX-118
  return total + feeFor(total);
}
