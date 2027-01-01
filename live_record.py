"""빗썸 실전매매 기록 → 잠가서(암호화) live-data 브랜치에 저장 (조회만, 주문 안 함)

- 자동매매 실행(alerts.yml 빗썸)이 매시 3분 alerts.py 다음에 불러요. 여기서 실패해도 주문과는 상관없어요.
- 비밀번호는 GitHub Secrets(빗썸 Secret Key + 텔레그램 토큰)로 만들어서 따로 넣을 칸이 없어요.
  처음 한 번(또는 비밀번호가 바뀌면) 텔레그램으로 보내요.
- 저장소가 공개라서 숫자는 AES-GCM으로 잠가서 올려요. 비밀번호 없이는 못 열어요.
- Fixie 무료 한도(한 달 500번)를 아끼려고, 빗썸 개인 API(계좌·주문 2번)는
  자동매매 상태가 바뀐 시간, 또는 마지막으로 읽은 지 20시간이 지났을 때만 불러요.
  현재가는 공개 시세라 Fixie를 안 거쳐요.
- Actions 로그는 누구나 볼 수 있어서 숫자·키·주소는 절대 출력하지 않아요.
"""
import base64
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta

import requests

import real

REPO = os.environ.get("GITHUB_REPOSITORY") or "parkxdoc-art/bithumb-fan-scanner"
BRANCH = "live-data"
FILE = "live.json"
ITER = 200000
ALPHA = "abcdefghijkmnpqrstuvwxyz23456789"      # 헷갈리는 l·o·0·1 뺀 32글자
REFETCH = 20 * 3600
VER = "0101a"   # 바꾸면 다음 기록 때 계좌·주문을 새로 읽음
STATE = "alerts_state.json"
ORDERS_QS = "states[]=wait&states[]=done&states[]=cancel&limit=100&order_by=desc"


def password():
    k = (os.environ.get("BITHUMB_SECRET_KEY", "") + "|" + os.environ.get("TELEGRAM_TOKEN", "")).encode()
    d = hmac.new(k, b"bithumb-live-dash-v1", hashlib.sha256).digest()
    s = "".join(ALPHA[b % 32] for b in d[:12])
    return f"{s[:4]}-{s[4:8]}-{s[8:]}"


def _norm(pw):
    return "".join(c for c in pw.lower() if c.isalnum())


def _key(pw, salt, it=ITER):
    return hashlib.pbkdf2_hmac("sha256", _norm(pw).encode(), salt, it, 32)


def lock(obj, pw):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_key(pw, salt)).encrypt(iv, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(), None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "it": ITER, "salt": b(salt), "iv": b(iv), "ct": b(ct)}


def unlock(box, pw):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    d = lambda k: base64.b64decode(box[k])
    return json.loads(AESGCM(_key(pw, d("salt"), int(box.get("it") or ITER))).decrypt(d("iv"), d("ct"), None))


def _git(args, cwd):
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=60)


def _remote():
    tok = os.environ.get("GH_TOKEN", "").strip()
    return f"https://x-access-token:{tok}@github.com/{REPO}.git" if tok else f"https://github.com/{REPO}.git"


class Offline(Exception):
    pass


def load_prev(pw, work):
    """live-data 브랜치의 지난 기록. 처음이거나 비밀번호가 바뀌었으면 {} · GitHub에 못 닿으면 Offline"""
    _git(["init", "-q"], work)
    ls = _git(["ls-remote", "--heads", _remote(), BRANCH], work)
    if ls.returncode != 0:
        raise Offline()
    if not ls.stdout.strip():
        return {}
    if _git(["fetch", "-q", "--depth=1", _remote(), BRANCH], work).returncode != 0:
        raise Offline()
    out = _git(["show", f"FETCH_HEAD:{FILE}"], work)
    if out.returncode != 0:
        return {}
    try:
        return unlock(json.loads(out.stdout), pw)
    except Exception:
        return {}


def push(box, work):
    with open(os.path.join(work, FILE), "w") as f:
        json.dump(box, f)
    with open(os.path.join(work, "README.md"), "w") as f:
        f.write("빗썸 실전매매 대시보드 기록이에요. 비밀번호로 잠겨 있어서 숫자는 볼 수 없어요. 자동으로 덮어써요.\n")
    _git(["checkout", "-q", "--orphan", "tmp-live"], work)
    _git(["add", FILE, "README.md"], work)
    c = _git(["-c", "user.name=live-record", "-c", "user.email=live-record@users.noreply.github.com",
              "commit", "-q", "-m", "실전매매 기록 (잠김)"], work)
    if c.returncode != 0:
        return False
    return _git(["push", "-q", "-f", _remote(), f"HEAD:refs/heads/{BRANCH}"], work).returncode == 0


def was_touched(o):
    """매수 주문 뒤 (스윙 24시간 · 나머지 6시간) 1시간봉 저가가 지정가 이하로 내려온 적 있나 · 공개 시세"""
    t = real._when(o.get("created_at"))
    lim = real._f(o.get("price"))
    if not t or not lim:
        return None
    hrs = 24 if str(o.get("client_order_id") or "").startswith("sw-") else 6
    end = min(t + timedelta(hours=hrs), datetime.now(real.KST))
    r = requests.get(real.API + "/v1/candles/minutes/60", params=dict(market=o["market"], count=hrs + 1,
                     to=end.strftime("%Y-%m-%d %H:%M:%S")), timeout=8)
    rows = r.json() if r.ok else []
    lows = [float(c["low_price"]) for c in rows if str(c.get("candle_date_time_kst", "")).replace("T", " ") >= t.strftime("%Y-%m-%d %H:00")]
    return bool(lows) and min(lows) <= lim


HALT_STREAK = 7          # 1/1 엉아: 연속 7번 이상 손해면
HALT_LOSS = 100000       #          또는 (시작부터 · 재개했으면 재개 때부터) 손익 -10만 원이면 → 새로 사는 것만 멈춤


def safety(data, now):
    """실전 안전장치: 새 매수만 멈추고(들고 있는 건 손절·익절 그대로 관리) 텔레그램으로 알림 · '재개'라고 보내면 다시 시작"""
    st = json.load(open(STATE))
    if st.get("halt"):
        return
    hb = st.get("haltBase") or {}
    after = hb.get("after", "")
    closed = [c for c in data.get("closed", []) if (c.get("day", "") + " " + c.get("sellAt", "")[-5:]) > after]
    streak = 0
    for c in closed:                       # 최근 것부터
        if c.get("pnl", 0) > 0:
            break
        streak += 1
    total = data.get("realized", 0) + data.get("unrealized", 0)
    loss = total - float(hb.get("total", 0))
    why = f"연속 {streak}번 손해" if streak >= HALT_STREAK else f"손익 {loss / 1e4:+.1f}만 원" if loss <= -HALT_LOSS else None
    if not why:
        return
    last = (closed[0].get("day", "") + " " + closed[0].get("sellAt", "")[-5:]) if closed else after
    st["halt"] = dict(at=f"{now:%Y-%m-%d %H:%M}", why=why, last=last, total=total)
    json.dump(st, open(STATE, "w"), ensure_ascii=False)
    tg(f"🛑 <b>[빗썸] 자동매매 안전장치 작동</b>\n\n이유: <b>{why}</b>\n(기준: 연속 {HALT_STREAK}번 손해 또는 -{HALT_LOSS // 10000}만 원)\n\n"
       f"• <b>새로 사는 건 멈췄어요</b> (스윙·급등주·단타·추세선 전부)\n• 지금 들고 있는 건 손절·익절 그대로 관리해요\n\n"
       f"문제를 찾고 고친 뒤 이 채팅에 <code>재개</code>라고 보내면 다시 사기 시작해요")
    print("안전장치 작동:", why)


def bot_fp():
    """자동매매 상태(살 주문·들고 있는 것)가 바뀌었는지 보는 지문 — 숫자는 안 남김"""
    try:
        st = json.load(open(STATE))
        # 1/1: 급등주(auto)만 보던 걸 단타·추세선·스윙·지키미까지 — 이게 없어서 단타 매매가 최대 20시간 늦게 잡혔음
        a = [(k, x.get("id"), x.get("state"), x.get("qty"), len(x.get("tps") or []))
             for k in ("auto", "dayauto", "tlauto", "swauto", "mine") for x in st.get(k, []) if isinstance(x, dict)]
        return hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest()[:16]
    except Exception:
        return ""


def tg(text):
    tok, chat = os.environ.get("TELEGRAM_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (tok and chat):
        return False
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data=dict(chat_id=chat, text=text, parse_mode="HTML"), timeout=20)
        return bool(r.json().get("ok"))
    except Exception:
        return False


def main():
    if not (os.environ.get("BITHUMB_ACCESS_KEY") and os.environ.get("BITHUMB_SECRET_KEY")):
        print("실전 기록: 빗썸 키가 없어서 건너뛰어요")
        return
    pw = password()
    now = datetime.now(real.KST)
    try:
        start = datetime.fromisoformat(os.environ.get("REAL_START") or "2026-12-21").replace(tzinfo=real.KST)
    except Exception:
        start = datetime(2026, 12, 21, tzinfo=real.KST)
    base = float(os.environ.get("REAL_BASE") or 1000000)
    work = tempfile.mkdtemp(prefix="live-")
    try:
        prev = load_prev(pw, work)
        fp = bot_fp()
        orders = dict(prev.get("orders") or {})
        accts = prev.get("accts")
        fetched = prev.get("fetchedTs") or 0
        need = accts is None or time.time() - fetched > REFETCH or (fp and fp != prev.get("fp")) or os.environ.get("LIVE_FORCE") == "1" or prev.get("ver") != VER
        if need:
            accts = real._get("/v1/accounts")
            for o in real._get("/v1/orders", ORDERS_QS):
                oid = o.get("uuid") or o.get("order_id")
                if oid:
                    orders[oid] = {k: o.get(k) for k in ("market", "side", "state", "created_at", "executed_volume",
                                                          "executed_funds", "paid_fee", "client_order_id", "price",
                                                          "volume", "remaining_volume")}
            fetched = time.time()
        touch = dict(prev.get("touch") or {})
        try:     # 12/30: 안 사진 봇 매수 주문 — 그 뒤 가격이 지정가에 닿았었나 (백테스트라면 샀을 자리)
            for oid, o in orders.items():
                o["_id"] = oid
                if oid in touch or o.get("side") != "bid" or o.get("state") != "cancel" or real._f(o.get("executed_volume")) > 0 \
                        or not real._bot(o):
                    o["_touched"] = touch.get(oid)
                    continue
                touch[oid] = o["_touched"] = was_touched(o)
        except Exception as e:
            print("닿음 확인 건너뜀", type(e).__name__)
        mk = {o.get("market") for o in orders.values() if o.get("market")}
        mk |= {f"KRW-{a['currency']}" for a in accts if a.get("currency") not in ("KRW", None)
               and real._f(a.get("balance")) + real._f(a.get("locked")) > 0}
        data = real.build(accts, list(orders.values()), real._prices(mk), start, base, now)
        data["fetchedAt"] = datetime.fromtimestamp(fetched, real.KST).strftime("%Y-%m-%d %H:%M")
        try:
            safety(data, now)
        except Exception as e:
            print("안전장치 확인 건너뜀", type(e).__name__)
        try:   # 12/22: 자동매매 목록 백업 (기록 캐시가 없어지거나 예전 것이 불러와질 때 alerts.py가 되살림)
            _s = json.load(open(STATE))
            bot = dict(savedAt=_s.get("savedAt", ""), auto=_s.get("auto", []), seenBuy=_s.get("seenBuy", []), tlauto=_s.get("tlauto", []), dayauto=_s.get("dayauto", []), swauto=_s.get("swauto", []), swrec=_s.get("swrec", []), mine=_s.get("mine", []), halt=_s.get("halt"), haltBase=_s.get("haltBase"))
        except Exception:
            bot = prev.get("bot")
        rec = dict(ver=VER, touch=touch, orders=orders, accts=accts, fetchedTs=fetched, fp=fp or prev.get("fp", ""), data=data, bot=bot)
        ok = push(lock(rec, pw), work)
        print("실전 기록: " + ("저장했어요" if ok else "저장 실패 (다음 시간에 다시)") + (" · 계좌 새로 읽음" if need else ""))
        if ok and not prev:
            sent = tg("🔐 [빗썸] 실전매매 대시보드 비밀번호\n\n<code>" + pw + "</code>\n\n"
                      "빗썸 스캐너 → 🤖 실전매매 대시보드에서 처음 한 번만 넣으면 폰이 기억해요. "
                      "다른 사람에게 보내지 마세요.\n숫자는 매시 3분쯤 바뀌어요. (조회만 하고 주문은 안 해요)")
            print("실전 기록: 비밀번호 " + ("보냄" if sent else "전송 실패"))
    except Exception as e:
        print("실전 기록 실패:", type(e).__name__)      # 공개 로그라 자세한 내용은 안 남김
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
    sys.exit(0)
