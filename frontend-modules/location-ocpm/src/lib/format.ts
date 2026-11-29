// Number formatting shared by all pages.

/** A count with thousands separators, "–" if missing. */
export const num = (value: number | null | undefined) =>
  value === null || value === undefined ? "–" : value.toLocaleString("en-GB");

/** A share (0..1) as a percentage, "–" if missing. */
export const pct = (share: number | null | undefined, digits = 0) =>
  share === null || share === undefined || Number.isNaN(share) ? "–" : `${(share * 100).toFixed(digits)} %`;

/**
 * A duration in seconds as a short text with at most two units, e.g. "2 h", "1 d 3 h", "4 min 30 s"; "–" if missing,
 * "0" for zero.
 */
export const duration = (seconds: number | null | undefined) => {
  if (seconds === null || seconds === undefined) return "–";
  if (seconds === 0) return "0";
  const units: [string, number][] = [["d", 86400], ["h", 3600], ["min", 60], ["s", 1]];
  const parts: string[] = [];
  let rest = Math.round(seconds);
  for (const [unit, size] of units) {
    const n = Math.floor(rest / size);
    if (n > 0 && parts.length < 2) parts.push(`${n} ${unit}`);
    if (n > 0) rest -= n * size;
    if (parts.length === 2) break;
  }
  return parts.join(" ") || `${seconds.toFixed(1)} s`;
};
