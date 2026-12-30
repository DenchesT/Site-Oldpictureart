/* Только публичные, версионированные ресурсы. Сеть для HTML, API и авторизации. */
const name = 'opa-static-v1';
self.addEventListener('activate',event=>event.waitUntil((async()=>{
  for (const key of await caches.keys()) if (key.startsWith('opa-static-') && key!==name) await caches.delete(key);
  await self.clients.claim();
})()));
let pruning = Promise.resolve();
self.addEventListener('fetch',event=>{
  const req=event.request, url=new URL(req.url);
  if(req.method!=='GET'||url.origin!==self.location.origin||req.headers.has('authorization')
      ||req.headers.has('range')||req.cache==='reload'||req.cache==='no-store') return;
  const image=/^\/images\/formats\/[0-9a-f]{20}(\.mini)?\.(avif|webp)$/.test(url.pathname) && !url.search;
  const asset=/^\/[a-z-]+\.(js|css)$/.test(url.pathname) && /^\?v=[0-9a-f]{8,10}$/.test(url.search);
  if(!image&&!asset) return;
  event.respondWith((async()=>{
    let cache;
    try {
      cache=await caches.open(name);
      const hit=await cache.match(req);
      if(hit) return hit;
    } catch (_) {return fetch(req);}
    const res=await fetch(req);
    if(res.status===200 && !res.redirected && !/private|no-store/i.test(res.headers.get('cache-control')||'')
        && /^(image\/|text\/css|(?:application|text)\/javascript)/i.test(res.headers.get('content-type')||'')) {
      const copy=res.clone();
      pruning=pruning.then(async()=>{
        await cache.put(req,copy);
        const keys=await cache.keys();
        if(keys.length>256) for(const key of keys.slice(0,32)) await cache.delete(key);
      }).catch(()=>{});
      event.waitUntil(pruning);
    }
    return res;
  })());
});
