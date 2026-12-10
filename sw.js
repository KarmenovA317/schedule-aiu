/* Service worker:
 *  - schedule data (data/schedule.json): NETWORK-FIRST → online always fresh, offline from cache
 *  - app shell & static assets: CACHE-FIRST → instant start, fully offline
 */
const VERSION = '11d00c857a'
const CACHE = `aiu-${VERSION}`
// cache names were 'eit26-4-…' before the site moved from /eit26-4-schedule/ (same origin): activate deletes those too
const DATA_CACHE = 'aiu-data' // survives app updates
const PRECACHE = ["./","./assets/index-Dq7nqUd3.js","./assets/index-reDXKsyD.css","./data/schedule.json","./manifest.webmanifest","./icon.svg","./icon-192.png","./icon-512.png","./apple-touch-icon.png"]
const DATA_KEY = new URL('./data/schedule.json', self.location).href

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE)
      await cache.addAll(PRECACHE.filter((u) => !u.includes('data/schedule.json')).map((u) => new Request(u, { cache: 'reload' })))
      const data = await caches.open(DATA_CACHE)
      if (!(await data.match(DATA_KEY))) {
        try {
          const res = await fetch(DATA_KEY, { cache: 'no-store' })
          if (res.ok) await data.put(DATA_KEY, res)
        } catch {
          /* offline install: data will be cached on first fetch */
        }
      }
      await self.skipWaiting()
    })(),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => (k.startsWith('aiu-') || k.startsWith('eit26-4-')) && k !== CACHE && k !== DATA_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET') return
  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return

  // Schedule data: network-first (query string ignored for the cache key).
  if (url.pathname.endsWith('/data/schedule.json')) {
    event.respondWith(
      (async () => {
        const cache = await caches.open(DATA_CACHE)
        try {
          const res = await fetch(request, { cache: 'no-store' })
          if (res.ok) {
            await cache.put(DATA_KEY, res.clone())
            return res
          }
          throw new Error(`HTTP ${res.status}`)
        } catch (e) {
          const cached = await cache.match(DATA_KEY, { ignoreVary: true, ignoreSearch: true })
          if (cached) return cached
          throw e
        }
      })(),
    )
    return
  }

  // App shell: cache-first. New deploys ship a new sw.js that precaches shell + assets together.
  if (request.mode === 'navigate') {
    event.respondWith(
      caches
        .open(CACHE)
        .then((cache) => cache.match('./', { ignoreVary: true }))
        .then((cached) => cached || fetch(request)),
    )
    return
  }

  // Static assets: cache-first, fall back to network and store.
  event.respondWith(
    caches.match(request, { ignoreVary: true }).then(
      (cached) =>
        cached ||
        fetch(request).then((res) => {
          if (res.ok) caches.open(CACHE).then((c) => c.put(request, res.clone()))
          return res
        }),
    ),
  )
})
