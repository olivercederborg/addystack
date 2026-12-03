export class ConversionDispatchError extends Error {
  constructor(
    readonly creditId: string,
    options: { cause: unknown },
  ) {
    super(`could not queue the conversion of credit ${creditId}`, options);
  }
}
