/** A trusted database timestamp; never accept a browser body as this value. */
export function expiryHeader(seconds: unknown, now = Date.now() / 1000): string {
  const value = typeof seconds === 'number' ? seconds : typeof seconds === 'string' && seconds.trim() ? Number(seconds) : NaN;
  if (!Number.isFinite(value) || value <= now || value > now + 30 * 86400 + 60) {
    throw new Error('Workspace expiry is invalid or expired');
  }
  return String(Math.floor(value));
}
