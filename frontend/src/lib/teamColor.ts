/** Team colours: glass tiles a team keeps everywhere (home, team page, reports). Chosen from
 *  the acronym, so no setting is needed and OPS is the same colour for everyone. All five
 *  keep white text above 4.5:1. */
const TILES = ['#0D6B66', '#2D3F6C', '#7A4E8C', '#A8492F', '#3F7D3A'] as const

export function teamColor(acronym: string): string {
  // FNV-1a. (A simple h*31+c hash is useless here: 31 ≡ 1 mod 5, so the colour would depend
  // only on the sum of the letters, and OPS, FAC and IT would all collide.)
  let h = 0x811c9dc5
  for (const ch of acronym.toUpperCase()) {
    h ^= ch.charCodeAt(0)
    h = Math.imul(h, 0x01000193) >>> 0
  }
  return TILES[h % TILES.length]
}
