"""Free phone notifications for staff (standard Web Push).

Staff open the dashboard on their phone, add it to the home screen, and tap "Turn on notifications".
The server then sends a short notice for new booking requests, callbacks and problems.

Privacy: notification text never contains customer names or phone numbers; staff open the
dashboard (login required) for details. Subscriptions are accepted only for the official push
services below, so a forged subscription cannot make the server call other hosts.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import threading
import time
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com",
              "web.push.apple.com", "notify.windows.com")


def allowed_endpoint(endpoint: str) -> bool:
    u = urlsplit(endpoint or "")
    host = (u.hostname or "").lower()
    if os.getenv("PUSH_ALLOW_LOCAL_TEST") == "1" and host in ("127.0.0.1", "localhost"):
        return True   # automated tests only
    return u.scheme == "https" and not u.username and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Notifier:
    def __init__(self, store, contact: str | None = None):
        self.store = store
        self.contact = contact or os.getenv("VAPID_CONTACT", "mailto:owner@example.invalid")
        self._keys = None

    # ---- VAPID keys (generated once, kept in the private database) ----
    def keys(self) -> dict:
        if self._keys:
            return self._keys
        k = self.store.get_setting("vapid_keys")
        if not k:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            priv = ec.generate_private_key(ec.SECP256R1())
            pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()).decode()
            pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            k = {"private_pem": pem, "public": _b64url(pub)}
            self.store.set_setting("vapid_keys", k, actor="system")
        self._keys = k
        return k

    def public_key(self) -> str:
        return self.keys()["public"]

    # ---- subscriptions ----
    def subscribe(self, sub: dict, email: str) -> None:
        endpoint = sub.get("endpoint") if isinstance(sub, dict) else None
        keys = sub.get("keys") if isinstance(sub, dict) else None
        if not isinstance(endpoint, str) or len(endpoint) > 1000 or not allowed_endpoint(endpoint):
            raise ValueError("Unsupported push service")
        if not isinstance(keys, dict) or not all(isinstance(keys.get(x), str) and 10 < len(keys[x]) < 200 for x in ("p256dh", "auth")):
            raise ValueError("Invalid subscription keys")
        self.store.save_push_sub(endpoint, {"p256dh": keys["p256dh"], "auth": keys["auth"]}, email)

    # ---- sending ----
    def send(self, title: str, body: str, kind: str = "info", only_email: str | None = None, wait: bool = False) -> None:
        """Send to every subscribed device (in the background unless wait=True). Never raises."""
        payload = json.dumps({"title": title[:80], "body": body[:180], "kind": kind, "url": "/dashboard", "ts": int(time.time())})
        subs = [s for s in self.store.push_subs() if not only_email or s["email"] == only_email]
        if not subs:
            return
        t = threading.Thread(target=self._deliver, args=(subs, payload), daemon=True)
        t.start()
        if wait:
            t.join(30)

    def _deliver(self, subs, payload):
        try:
            from pywebpush import WebPushException, webpush
            from py_vapid import Vapid
            vapid = Vapid.from_pem(self.keys()["private_pem"].encode())
        except Exception as e:  # library or key problem
            log.warning("Push unavailable (%s)", type(e).__name__)
            return
        for s in subs:
            if not allowed_endpoint(s["endpoint"]):
                continue
            try:
                webpush({"endpoint": s["endpoint"], "keys": s["keys"]}, payload, vapid_private_key=vapid,
                        vapid_claims={"sub": self.contact}, ttl=3600, timeout=10)
                self.store.push_sent(s["endpoint"])
            except WebPushException as e:
                code = getattr(getattr(e, "response", None), "status_code", None)
                if code in (404, 410):          # device unsubscribed
                    self.store.delete_push_sub(s["endpoint"])
                else:
                    log.warning("Push failed (HTTP %s)", code)
            except Exception as e:
                log.warning("Push failed (%s)", type(e).__name__)
