"""用法：python3 run.py <模型> [文件名...]，例如 python3 run.py gemini-3-pro-image night-event"""
import re, sys, concurrent.futures as cf
from pathlib import Path
import gemini
SRC = Path(__file__).resolve().parents[1] / "prompts.md"
OUT = SRC.parent
text = SRC.read_text()
suffix = re.search(r"> (Hyperreal.*)", text).group(1)
rows = re.findall(r"^\| `([\w-]+)\.png` \|[^|]*\|[^|]*\| (.+?) \|$", text, re.M)
only = set(sys.argv[2:])
model = sys.argv[1]
jobs = [(n, p) for n, p in rows if not only or n in only]
def go(job):
    n, p = job
    return gemini.generate(model, p + " " + suffix, OUT / f"{n}.png")
with cf.ThreadPoolExecutor(4) as ex:
    for r in ex.map(go, jobs):
        print(r)
