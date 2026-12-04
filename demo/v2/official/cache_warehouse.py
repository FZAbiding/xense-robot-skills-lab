"""Mirror linked NVIDIA warehouse USD layers/material files into an external asset root."""
import concurrent.futures
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote
from pxr import Sdf

root = Path(sys.argv[1]).resolve()
pending = {root / "Isaac/Environments/Simple_Warehouse/warehouse.usd"}
seen = set()
url = "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/"
def fetch(p):
    local = p.relative_to(root)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".download")
        subprocess.run(["curl","--fail","--silent","--show-error","--retry","2","--max-time","120",
                        "-o", str(tmp), url + quote(str(local))],check=True)
        tmp.replace(p)
    if p.suffix.lower() in {".usd",".usdc",".usda"}:
        refs = re.findall(r"@([^@\n]+)@", Sdf.Layer.FindOrOpen(str(p)).ExportToString())
    elif p.suffix.lower() == ".mdl":
        refs = re.findall(r'"([^"]+\.(?:png|jpg|jpeg|dds|exr|tga))"', p.read_text(errors="replace"),re.I)
        refs += ["./" + name + ".mdl" for name in re.findall(r"(?:using|import) \.::(\w+)", p.read_text(errors="replace"))]
    else:
        refs = []
    return {(p.parent / r).resolve() for r in refs if not r.startswith(("/", "http:", "https:", "omniverse:")) and ("/" in r or Path(r).suffix.lower() != ".mdl")}
with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
    while pending:
        seen.update(pending)
        print("fetching",len(pending),"total",len(seen),flush=True)
        pending = set().union(*pool.map(fetch, pending)) - seen
print("cached",len(seen),"files",sum(p.stat().st_size for p in seen),"bytes")
