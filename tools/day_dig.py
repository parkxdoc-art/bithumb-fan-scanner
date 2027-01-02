"""1/1 엉아: 단타 3년 매매 전부 뽑기 (신호 종류 · 시간 · 매매 순간 시장 상태 · 최대 상승/하락) — 손절 원인 분석용"""
import base64, json, os, sys, time, zlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
_b = json.loads(os.environ.get("BT_BODY") or "{}")
t0 = time.time()
fn, mk, _ = app.KINDS["bt"]
r = fn(mk(dict(days=int(_b.get("days", 1095)), **{k: v for k, v in _b.items() if k != "days"})), progress=lambda d, t, mm: None)
T = []
for x in r["trades"]:
    T.append({k: (round(v, 4) if isinstance(v, float) else v) for k, v in x.items() if isinstance(v, (int, float, str, bool)) or v is None})
print("매매", len(T), "키", sorted(T[0]) if T else None, flush=True)
_z = base64.b64encode(zlib.compress(json.dumps(T, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 0 {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n매매", len(T), f"({(time.time() - t0) / 60:.0f}분)", flush=True)
