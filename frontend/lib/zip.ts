/* ZIP checks that need no data, shared by the Proxy (for a real 404 status) and the
   not-found pages (for the right message). Whether a ZIP really exists is up to the
   API; these only rule out what can't be a Texas ZIP. */

/* five ASCII digits; full-width digits and the like don't count */
export function isZipFormat(zip: string) {
  return /^[0-9]{5}$/.test(zip)
}

/* The 3-digit prefixes Texas ZIPs use: 750-799, 733 (Austin), 885 (El Paso) and the
   few Texas towns served from Oklahoma's 739 and New Mexico's 884 */
const TEXAS_PREFIXES = new Set(["733", "739", "884", "885"])

export function isTexasZipRange(zip: string) {
  if (!isZipFormat(zip)) return false
  const prefix = zip.slice(0, 3)
  return (prefix >= "750" && prefix <= "799") || TEXAS_PREFIXES.has(prefix)
}

/* Why a ZIP page wasn't found, for its message */
export function zipNotFoundReason(zip: string): "format" | "not-texas" {
  return isZipFormat(zip.trim()) ? "not-texas" : "format"
}
