/**
 * Backend-side helpers: read what the server actually sends, without a browser.
 * Owned by the API agent; the full-stack e2e tests reuse these.
 */

const ENTITIES: Record<string, string> = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'", '&#x27;': "'" };

export function decodeEntities(text: string): string {
  return text.replace(/&(amp|lt|gt|quot|#39|#x27);/g, (m) => ENTITIES[m] ?? m);
}

/** Text of the <title> element, entity-decoded and whitespace-normalised. */
export function extractTitle(html: string): string {
  const m = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  return m ? normalise(decodeEntities(m[1])) : '';
}

/** Unique itinerary paths (/view/<id>/<slug>) linked from a page's HTML. */
export function extractItineraryPaths(html: string): string[] {
  const found = new Set<string>();
  for (const m of html.matchAll(/href="((?:https?:\/\/[^"/]+)?\/view\/[^"#?]+)[^"]*"/gi)) {
    found.add(m[1].replace(/^https?:\/\/[^/]+/i, ''));
  }
  return [...found];
}

export function normalise(text: string): string {
  return text.replace(/\s+/g, ' ').trim().toLowerCase();
}
