// The video map (#2026): one entry per DDK video, keyed by its id. The gallery
// grid, the filters and every <Watch id="…"/> embed are generated from
// data/videos.json, so nothing is copied by hand.
//
// An entry with `url: null` is a "coming" video: its card and embed say so, and
// no player is rendered. The video repo's manifest (#2027) supplies the url.
//
// validateVideoMap() returns a list of problems; the test in videos.test.mjs
// fails on any of them, and the Watch component throws on an unknown id.

export const TAGS = ['Intro', 'Feature', 'Tutorial']

const FIELDS = ['title', 'module', 'tag', 'page', 'duration', 'url', 'issue']

/**
 * @param {Record<string, any>} map
 * @param {(route: string) => boolean} pageExists  true when a docs route resolves to a content file
 * @returns {string[]}
 */
export function validateVideoMap(map, pageExists) {
  const problems = []
  for (const [id, v] of Object.entries(map)) {
    if (!/^[a-z0-9][a-z0-9-]*$/.test(id)) problems.push(`${id}: id must be kebab-case`)
    for (const f of FIELDS) {
      if (!(f in v)) problems.push(`${id}: missing "${f}"`)
    }
    if (typeof v.title !== 'string' || !v.title) problems.push(`${id}: title must be a non-empty string`)
    if (typeof v.module !== 'string' || !v.module) problems.push(`${id}: module must be a non-empty string`)
    if (!TAGS.includes(v.tag)) problems.push(`${id}: tag must be one of ${TAGS.join(', ')}, got ${JSON.stringify(v.tag)}`)
    if (typeof v.page !== 'string' || !v.page.startsWith('/')) problems.push(`${id}: page must be a root-relative route`)
    else if (!pageExists(v.page)) problems.push(`${id}: page ${v.page} does not exist under content/`)
    if (v.url !== null && !(typeof v.url === 'string' && /^https:\/\//.test(v.url))) {
      problems.push(`${id}: url must be null or an https URL`)
    }
    if (v.duration !== null && !(Number.isInteger(v.duration) && v.duration > 0)) {
      problems.push(`${id}: duration must be null or a positive number of seconds`)
    }
  }
  return problems
}

/** Video ids referenced by <Watch id="…"/> in an MDX source. */
export function watchIds(src) {
  return [...src.matchAll(/<Watch\s+id="([^"]+)"/g)].map(m => m[1])
}
