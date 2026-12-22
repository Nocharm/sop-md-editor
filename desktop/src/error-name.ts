// What a log line may say about an error: its class name only — messages can carry paths, addresses or token text.

export function readErrorName(error: unknown): string {
  return error instanceof Error ? error.name : typeof error;
}
