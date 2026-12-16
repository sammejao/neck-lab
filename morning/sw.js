// Morning Check-in service worker: opens offline, and picks up new versions on the next online launch.
const CACHE="checkin-v2";
const SHELL=["./","./index.html","./manifest.json","./icon.svg","./icon-192.png","./icon-512.png","./apple-touch-icon.png"];
self.addEventListener("install",e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting()))});
self.addEventListener("activate",e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k.startsWith("checkin-")&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener("fetch",e=>{
  const r=e.request;if(r.method!=="GET")return;
  const url=new URL(r.url);if(url.origin!==location.origin)return;
  // The page: network first so updates show up, cached copy when offline.
  if(r.mode==="navigate"||url.pathname.endsWith("/index.html")){
    e.respondWith(fetch(r,{cache:"no-cache"}).then(res=>{if(res.ok){const c=res.clone();caches.open(CACHE).then(x=>x.put("./index.html",c))}return res}).catch(()=>caches.match("./index.html")));return}
  // Icons and manifest: cache first.
  e.respondWith(caches.match(r).then(hit=>hit||fetch(r)));
});
self.addEventListener("notificationclick",e=>{e.notification.close();e.waitUntil(self.clients.matchAll({type:"window"}).then(cs=>cs.length?cs[0].focus():self.clients.openWindow("./")))});
