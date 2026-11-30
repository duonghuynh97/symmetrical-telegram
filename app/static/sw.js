// Service worker: shows staff notifications and opens the dashboard when tapped.
self.addEventListener('push', (event) => {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch (e) { d = { title: 'Salon receptionist', body: event.data && event.data.text() }; }
  event.waitUntil(self.registration.showNotification(d.title || 'Salon receptionist', {
    body: d.body || '',
    icon: '/dashboard/icon-192.png',
    badge: '/dashboard/icon-192.png',
    tag: d.kind === 'request' ? undefined : d.kind,   // group repeated alerts of the same kind
    data: { url: d.url || '/dashboard' },
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || '/dashboard';
  event.waitUntil(clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
    for (const w of wins) { if (w.url.includes('/dashboard') && 'focus' in w) return w.focus(); }
    return clients.openWindow(url);
  }));
});
