/** What to tell the person about a reply that failed. A validation error comes
 * as a list, and a proxy error is not even JSON. */
export async function errorText(res, fallback) {
  const { detail } = await res.json().catch(() => ({}));
  if (Array.isArray(detail)) return detail[0]?.msg?.replace('Value error, ', '') || fallback;
  if (typeof detail === 'string') return detail;
  return res.status === 504 ? 'O servidor demorou demais para responder.' : fallback;
}
