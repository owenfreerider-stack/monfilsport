// News Sport : marche aussi sans reseau (derniere version gardee sur le telephone)
const C='mfs-v35';
self.addEventListener('install',e=>{e.waitUntil(caches.open(C).then(c=>c.addAll(['./','index.html','manifest.webmanifest','icon-192.png'])));self.skipWaiting()});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C).map(x=>caches.delete(x)))));self.clients.claim()});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(e.request.method!=='GET'||u.origin!==location.origin)return;
 // toujours essayer le reseau d'abord (news fraiches), sinon la copie gardee
 const key=u.pathname.includes('/data/')?new Request(u.origin+u.pathname):e.request;
 e.respondWith(fetch(e.request).then(r=>{if(r.ok){const cp=r.clone();caches.open(C).then(c=>c.put(key,cp))}return r}).catch(()=>caches.match(key).then(r=>r||caches.match('index.html'))))});
// notifications : le point des news (8h, 12h, 16h, 20h)
self.addEventListener('push',e=>{let d={};try{d=e.data?e.data.json():{}}catch(_){d={body:e.data&&e.data.text()}}
 e.waitUntil(Promise.all([(d.badge&&self.navigator&&self.navigator.setAppBadge)?self.navigator.setAppBadge(d.badge).catch(()=>{}):null,self.registration.showNotification(d.title||'News Sport',{body:d.body||'',icon:'icon-192.png',badge:'icon-192.png',tag:d.tag||'ns',data:{url:d.url||'./'}})]))});
self.addEventListener('notificationclick',e=>{e.notification.close();const url=new URL((e.notification.data&&e.notification.data.url)||'./',self.registration.scope).href;
 e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(l=>{for(const c of l){if('focus' in c){c.navigate&&c.url!==url&&c.navigate(url).catch(()=>{});return c.focus()}}return clients.openWindow(url)}))});
