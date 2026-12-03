/** The fee, in minor units, charged on an order of `totalMinor`. */
export function feeFor(totalMinor: number) {
  // round up so we never undercharge
  return Math.ceil(totalMinor * 0.015);
}
