"""12/22 한투 자동매매 기록 잠금 백업 (kis-data 브랜치) — 기록(캐시)이 없어지거나 예전 것이 불러와져도
들고 있는 종목·손절선을 잊지 않게. 저장소가 공개라 AES-GCM으로 잠가서 올림 (비밀번호 = 한투 Secret + 텔레그램 토큰에서 만듦)"""
import hashlib
import hmac
import json
import os
import shutil
import tempfile

import live_record as L

BRANCH, FILE = "kis-data", "kis.json"


def _pw():
    k = (os.environ.get("KIS_APP_SECRET", "") + "|" + os.environ.get("TELEGRAM_TOKEN", "")).encode()
    d = hmac.new(k, b"kis-backup-v1", hashlib.sha256).digest()
    return "".join(L.ALPHA[b % 32] for b in d[:16])


def _ok():
    return bool(os.environ.get("KIS_APP_SECRET") and os.environ.get("TELEGRAM_TOKEN") and os.environ.get("GH_TOKEN"))


def pull():
    """백업 {savedAt, kis} 또는 {}"""
    if not _ok():
        return {}
    work = tempfile.mkdtemp(prefix="kisb-")
    try:
        L._git(["init", "-q"], work)
        if L._git(["fetch", "-q", "--depth=1", L._remote(), BRANCH], work).returncode != 0:
            return {}
        out = L._git(["show", f"FETCH_HEAD:{FILE}"], work)
        return L.unlock(json.loads(out.stdout), _pw()) if out.returncode == 0 else {}
    except Exception as e:
        print("한투 백업 읽기 실패", type(e).__name__)
        return {}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def fp(kis):
    """바뀌었는지 보는 지문 (지금 가격 같은 매분 바뀌는 값은 뺌)"""
    k = kis or {}
    pos = {c: {x: p.get(x) for x in ("qty", "entry", "stop", "tp", "selling", "closing", "tpHold")} for c, p in (k.get("pos") or {}).items()}
    return hashlib.sha256(json.dumps([pos, k.get("pending"), k.get("plan"), k.get("bought")], sort_keys=True, default=str).encode()).hexdigest()[:16]


def push(st):
    """바뀌었을 때만 올림. 실패해도 매매와 상관없음"""
    if not _ok() or not st.get("kis"):
        return
    f = fp(st["kis"])
    if f == st.get("kisFp"):
        return
    work = tempfile.mkdtemp(prefix="kisb-")
    try:
        L._git(["init", "-q"], work)
        with open(os.path.join(work, FILE), "w") as fh:
            json.dump(L.lock(dict(savedAt=st.get("savedAt", ""), kis=st["kis"]), _pw()), fh)
        L._git(["checkout", "-q", "--orphan", "tmp"], work)
        L._git(["add", FILE], work)
        L._git(["-c", "user.name=kis-backup", "-c", "user.email=kis-backup@users.noreply.github.com", "commit", "-q", "-m", "한투 기록 (잠김)"], work)
        if L._git(["push", "-q", "-f", L._remote(), f"HEAD:refs/heads/{BRANCH}"], work).returncode == 0:
            st["kisFp"] = f
    except Exception as e:
        print("한투 백업 실패", type(e).__name__)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def restore(st):
    """백업이 지금 기록보다 새것이면 한투 기록만 되돌림 → 알림 문구 (없으면 None)"""
    bk = pull()
    if bk.get("kis") and bk.get("savedAt", "") > st.get("savedAt", ""):
        st["kis"] = bk["kis"]
        st["kisFp"] = fp(bk["kis"])
        n = len((bk["kis"].get("pos") or {}))
        return f"🛟 한투 자동매매 기록을 백업({bk['savedAt']})으로 되돌렸어요 · 들고 있는 종목 {n}개"
    return None
