// 앱으로 설치할 수 있게만 하는 최소 서비스워커. 캐시하지 않음 (항상 최신 화면·데이터)
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET" || !e.request.url.startsWith(self.location.origin)) return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    "<meta charset=utf-8><meta name=viewport content='width=device-width'><p style='font:16px sans-serif;padding:24px'>인터넷 연결을 확인해주세요. 서버가 잠들어 있었다면 30초~1분 뒤 다시 열어주세요.</p>",
    {headers: {"Content-Type": "text/html; charset=utf-8"}})));
});
