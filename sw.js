// Service worker: เก็บตัวแอปไว้ในเครื่อง ให้เปิดได้แม้ไม่มีสัญญาณ
// แก้ VERSION ทุกครั้งที่อัปเดตไฟล์ เพื่อให้เครื่องผู้ใช้โหลดของใหม่
const VERSION = "kontadyang-v9";
const SHELL = ["./", "./index.html", "./manifest.json", "./prices.json",
  "./icons/icon-192.png", "./lib/leaflet.js", "./lib/leaflet.css", "./icons/icon-512.png", "./icons/apple-touch-icon.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  // พยากรณ์อากาศ: ต้องสดเสมอ ให้แอปจัดการเอง (มีสำรองข้อมูลล่าสุดใน localStorage)
  if (url.hostname.endsWith("open-meteo.com")) return;
  // ฟอนต์: ใช้ของในเครื่องก่อน แล้วอัปเดตเบื้องหลัง
  if (url.hostname.includes("fonts.g")) {
    e.respondWith(caches.open(VERSION).then(async c => {
      const hit = await c.match(e.request);
      const net = fetch(e.request).then(r => { c.put(e.request, r.clone()); return r; }).catch(() => hit);
      return hit || net;
    }));
    return;
  }
  // ตัวแอป: ใช้เน็ตก่อน (ได้เวอร์ชันใหม่) ถ้าไม่มีเน็ตใช้ของในเครื่อง
  if (url.origin === self.location.origin) {
    e.respondWith(fetch(e.request)
      .then(r => { const copy = r.clone(); caches.open(VERSION).then(c => c.put(e.request, copy)); return r; })
      .catch(() => caches.match(e.request).then(r => r || caches.match("./index.html"))));
  }
});
