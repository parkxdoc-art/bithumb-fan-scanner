import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import krx
d = krx.delisted()
print("DUMP_START")
print(json.dumps([[c, n, m, krx.DELISTED[c]] for c, n, m, _ in d], ensure_ascii=False))
print("DUMP_END", len(d))
