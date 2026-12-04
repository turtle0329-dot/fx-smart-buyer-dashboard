"""앱(PWA) 알림: 웹 푸시 (RFC 8291 aes128gcm 암호화 + RFC 8292 VAPID).

외부 푸시 라이브러리 없이 cryptography만 사용.
- 서버 키(VAPID)는 처음 쓸 때 만들어 DATA/vapid.json에 저장 (공개 저장소에 올라가지 않음)
- 폰/PC의 구독 정보는 DATA/push_subs.json
- iPhone은 iOS 16.4 이상 + 홈 화면에 추가한 앱에서만 알림 가능
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
import threading
import time
import urllib.parse
from pathlib import Path

import requests

from fxbuyer import ledger
from .plain import plain

_lock = threading.Lock()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def available() -> bool:
    try:
        import cryptography  # noqa: F401
        return True
    except ImportError:
        return False


def _vapid_path() -> Path:
    return ledger.DATA / "vapid.json"


def _subs_path() -> Path:
    return ledger.DATA / "push_subs.json"


def _keys():
    """(개인키 객체, 공개키 base64url). 없으면 만들어 저장."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    p = _vapid_path()
    with _lock:
        if p.exists():
            priv = serialization.load_pem_private_key(json.loads(p.read_text())["private_pem"].encode(), None)
        else:
            priv = ec.generate_private_key(ec.SECP256R1())
            pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()).decode()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"private_pem": pem}))
            os.chmod(p, 0o600)
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, _b64(pub)


def public_key() -> str:
    return _keys()[1]


# ── 구독 목록 ──────────────────────────────────────────
def load_subs() -> list[dict]:
    try:
        return json.loads(_subs_path().read_text())
    except (OSError, ValueError):
        return []


def _save_subs(subs: list[dict]) -> None:
    p = _subs_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(subs))
    tmp.replace(p)


def add_sub(sub: dict, label: str = "") -> int:
    ep = str(sub.get("endpoint", ""))
    keys = sub.get("keys") or {}
    if not ep.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
        raise ValueError("구독 정보가 올바르지 않아요")
    with _lock:
        subs = [s for s in load_subs() if s["endpoint"] != ep]
        subs.append({"endpoint": ep, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]},
                     "label": label[:60], "added": int(time.time())})
        _save_subs(subs[-10:])  # 기기 최대 10대
        return len(subs[-10:])


def remove_sub(endpoint: str) -> None:
    with _lock:
        _save_subs([s for s in load_subs() if s["endpoint"] != endpoint])


def has_subs() -> bool:
    return bool(load_subs())


# ── 암호화 (RFC 8291) ─────────────────────────────────
def _hkdf(salt: bytes, ikm: bytes, info: bytes, n: int) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:n]


def encrypt(payload: bytes, p256dh: str, auth: str, *, salt: bytes | None = None, as_priv=None) -> bytes:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    ua_pub_b = _unb64(p256dh)
    ua_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_b)
    as_priv = as_priv or ec.generate_private_key(ec.SECP256R1())
    as_pub_b = as_priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = as_priv.exchange(ec.ECDH(), ua_pub)
    ikm = _hkdf(_unb64(auth), shared, b"WebPush: info\x00" + ua_pub_b + as_pub_b, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack(">I", 4096) + bytes([len(as_pub_b)]) + as_pub_b + body


def decrypt(data: bytes, ua_priv, auth: str) -> bytes:
    """테스트용: 받는 쪽(브라우저) 복호화."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, idlen = data[:16], data[20]
    as_pub_b, body = data[21:21 + idlen], data[21 + idlen:]
    ua_pub_b = ua_priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = ua_priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub_b))
    ikm = _hkdf(_unb64(auth), shared, b"WebPush: info\x00" + ua_pub_b + as_pub_b, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    return AESGCM(cek).decrypt(nonce, body, None).rstrip(b"\x00")[:-1]


# ── VAPID (RFC 8292) ──────────────────────────────────
def vapid_header(endpoint: str, priv=None, pub: str | None = None, sub: str | None = None) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    if priv is None:
        priv, pub = _keys()
    u = urllib.parse.urlparse(endpoint)
    sub = sub or os.environ.get("FX_PUBLIC_URL", "").rstrip("/") or "mailto:fx-buyer@example.invalid"
    if not sub.startswith(("https://", "mailto:")):
        sub = "mailto:fx-buyer@example.invalid"
    head = _b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = _b64(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": sub},
                             separators=(",", ":")).encode())
    r, s = decode_dss_signature(priv.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    sig = _b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{claims}.{sig}, k={pub}"


# ── 보내기 ─────────────────────────────────────────────
def message(text: str, *, action: tuple[str, str] | None = None, url: str = "/plan", tag: str | None = None) -> dict:
    """알림 내용. 첫 줄 = 제목, 나머지 = 본문. action = (버튼 이름, 서버 동작 data)."""
    lines = [x for x in plain(text or "").strip().splitlines()]
    title = (lines[0] if lines else "환전 알림")[:80]
    body = "\n".join(lines[1:]).strip()[:600]
    m = {"title": title, "body": body, "url": url}
    if tag:
        m["tag"] = tag
    if action:
        m["action"] = {"label": plain(action[0])[:30], "data": action[1][:120]}
    return m


LAST_ERROR = {"text": ""}  # 마지막 실패 이유 (알림 테스트 화면에 보여줌)


def send(msg: dict, ttl: int = 6 * 3600) -> int:
    """모든 기기로 보냄. 성공 수. 만료된 구독(404/410)은 지움."""
    subs = load_subs()
    LAST_ERROR["text"] = ""
    if not available():
        LAST_ERROR["text"] = "서버 알림 기능이 꺼져 있음 (update.sh 실행 필요)"
        return 0
    if not subs:
        LAST_ERROR["text"] = "서버에 등록된 기기가 없음"
        return 0
    payload = json.dumps(msg, ensure_ascii=False).encode()
    ok = 0
    for s in subs:
        try:
            body = encrypt(payload, s["keys"]["p256dh"], s["keys"]["auth"])
            r = requests.post(s["endpoint"], data=body, timeout=10, headers={
                "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                "TTL": str(ttl), "Urgency": "high", "Authorization": vapid_header(s["endpoint"])})
            if r.status_code in (404, 410):
                remove_sub(s["endpoint"])
                LAST_ERROR["text"] = "기기 등록이 만료됨 (알림 끄고 다시 켜기)"
            elif r.status_code < 300:
                ok += 1
            else:
                LAST_ERROR["text"] = f"알림 서비스 거절 {r.status_code}"
                print(f"[push] {r.status_code} {r.text[:120]}", flush=True)
        except Exception as e:  # noqa: BLE001
            LAST_ERROR["text"] = f"보내기 실패: {e}"[:120]
            print(f"[push] 실패: {e}", flush=True)
    return ok
