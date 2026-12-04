// Minimal service worker — ilovani "Bosh ekranga qo'shish" mumkin bo'lishi uchun
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => self.clients.claim());
self.addEventListener('fetch', () => {});
