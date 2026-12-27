const hits = new Map<string, number[]>();
const MAX_TRACKED_CLIENTS = 10_000;

/**
 * In-memory sliding window rate limiter with a bounded client table.
 */
export function allowed(ip: string, limit = 20, windowMs = 60_000): boolean {
  const now = Date.now();
  const arr = (hits.get(ip) ?? []).filter((t) => now - t < windowMs);
  if (arr.length >= limit) {
    hits.set(ip, arr);
    return false;
  }
  arr.push(now);
  hits.set(ip, arr);

  if (hits.size > MAX_TRACKED_CLIENTS) {
    for (const [key, timestamps] of hits) {
      const fresh = timestamps.filter((t) => now - t < windowMs);
      if (fresh.length) hits.set(key, fresh);
      else hits.delete(key);
    }
    while (hits.size > MAX_TRACKED_CLIENTS) {
      const oldest = hits.keys().next().value;
      if (oldest === undefined) break;
      hits.delete(oldest);
    }
  }

  return true;
}
