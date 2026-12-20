export function backoffDelay(
  attempt: number,
  base = 500,
  max = 8000,
  rand: () => number = Math.random,
): number {
  const exponential = Math.min(max, base * 2 ** Math.max(0, attempt))
  const jitter = exponential * 0.2 * (rand() - 0.5)
  return Math.round(Math.min(max, Math.max(base * 0.5, exponential + jitter)))
}
