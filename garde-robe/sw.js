const V='garde-721c280a',I='garde-img';
const A=['./','data.json','manifest.webmanifest','habits-180.png','habits-192.png'];
self.addEventListener('install',e=>{self.skipWaiting();e.waitUntil(caches.open(V).then(c=>c.addAll(A)))});
self.addEventListener('activate',e=>e.waitUntil((async()=>{for(const k of await caches.keys())if(k.startsWith('garde-')&&k!=V&&k!=I)await caches.delete(k);await self.clients.claim();
 try{const c=await caches.open(I),J=await(await fetch('data.json')).json(),P=[...Object.values(J.items),...Object.values(J.buys)].filter(x=>x.img).map(x=>'img/'+x.img+'.webp');for(const p of P)if(!await c.match(p))await c.add(p).catch(()=>{})}catch{}})()));
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(e.request.method!='GET')return;const font=/fonts\.(googleapis|gstatic)\.com$/.test(u.hostname);if(u.origin!=location.origin&&!font)return;
 if(font||u.pathname.includes('/img/')){e.respondWith(caches.open(I).then(async c=>await c.match(e.request)||fetch(e.request).then(r=>{if(r.ok||r.type=='opaque')c.put(e.request,r.clone());return r})));return}
 if(u.pathname.endsWith('version.json')){e.respondWith(fetch(e.request,{cache:'no-store'}));return}
 e.respondWith(fetch(new Request(e.request.url,{cache:'no-cache',credentials:'same-origin'})).then(r=>{if(r.ok){const k=r.clone();e.waitUntil(caches.open(V).then(c=>c.put(e.request,k)))}return r}).catch(()=>caches.match(e.request,{ignoreSearch:true}).then(r=>r||caches.match('./'))))});
