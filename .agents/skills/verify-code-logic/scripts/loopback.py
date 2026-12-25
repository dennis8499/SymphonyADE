"""Direct Python route handlers over a disposable loopback-only HTTP adapter."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from catalog import require, save
from frontends import tool
from instrument import PY_TRACE

# Execute the original callable; no synthetic return values or inserted expected values.
SERVER = (
    PY_TRACE.split("for mod,owner,name,key,args")[0]
    + """
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
routes=json.load(open("vlc_routes.json",encoding="utf8"))
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def dispatch(self):
        VLogic.events=[]
        path=urlsplit(self.path)
        try:
            mod,name,params=routes[path.path]
            length=int(self.headers.get("content-length",0))
            if not 0<=length<=1048576: raise ValueError("size")
            data=json.loads(self.rfile.read(length)) if length else {k:v[0] for k,v in parse_qs(path.query).items()}
            args=[data[n] for n in params] if isinstance(data,dict) and all(k in data for k in params) else [data]
            fn=getattr(importlib.import_module(mod),name)
            VLogic.events=[]
            result=fn(*args)
            if inspect.isawaitable(result):result=asyncio.run(result)
            body=json.dumps(result,allow_nan=False).encode()
            self.send_response(200)
        except Exception:
            body=b"null"
            self.send_response(500)
        self.send_header("content-type","application/json")
        self.send_header("content-length",str(len(body)))
        self.send_header("x-vlc",json.dumps(VLogic.events))
        self.end_headers()
        self.wfile.write(body)
    do_GET=do_POST=do_PATCH=do_PUT=do_DELETE=dispatch
server=HTTPServer(("127.0.0.1",int(sys.argv[1])),Handler)
print("VLC_PORT",server.server_port,flush=True)
server.serve_forever()
"""
)

CLIENT = """
const original=globalThis.fetch;
const linked=require("./vlc_link.json");
globalThis.fetch=async (url,options)=>{
    const target=new URL(String(url),"http://localhost");
    if(!linked.routes.includes(target.pathname)) throw new Error("external boundary");
    const res=await original("http://127.0.0.1:"+linked.port+target.pathname+target.search,options);
    if(!res.ok)throw new Error("route unavailable");
    globalThis.__vlc__.events.push(...JSON.parse(res.headers.get("x-vlc")));
    return res;
};
"""


def endpoints(funcs):
    result = {}
    for f in funcs.values():
        if f["lang"] != "js":
            continue
        for n in f["steps"]:
            targets = n.get("remote", [])
            if len(targets) == 1 and n["effect"] == "http" and n["name"] == "fetch":
                target = funcs[targets[0]]
                if target["lang"] == "py" and not target["owner"] and target["direct"]:
                    result[n["endpoint"]] = [
                        target["path"][:-3].replace("/", "."),
                        target["name"],
                        target["inputs"],
                    ]
    return result


@contextmanager
def linked(ctx, folder, trace, mode, timeout, stage, prefix, image):
    root, index, funcs = ctx
    routes = endpoints(funcs)
    if not routes:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="vlc-route-") as tmp:
        runner = Path(tmp).resolve()
        stage(runner, root, index, funcs, {}, "py", trace)
        save(runner / "vlc_routes.json", routes)
        require(not (runner / "vlc_service.py").exists(), "保留測試入口名稱")
        save(runner / "vlc_service.py", SERVER)
        # Separate origins share one network namespace whose only device is loopback.
        service = None
        process = None
        try:
            if mode == "docker":
                command, service = prefix(runner)
                p = subprocess.run(
                    command
                    + [
                        "-d",
                        "-w",
                        "/src",
                        "--entrypoint",
                        "python",
                        image,
                        "-I",
                        "-B",
                        "-X",
                        "utf8",
                        "/src/vlc_service.py",
                        "8123",
                    ],
                    cwd=runner,
                    timeout=timeout,
                    encoding="utf8",
                    capture_output=True,
                )
                require(p.returncode == 0, p.stderr[:200])
                ident = p.stdout.strip()
                deadline = time.monotonic() + min(timeout, 15)
                while time.monotonic() < deadline:
                    logs = subprocess.run(
                        [tool("docker"), "logs", ident],
                        cwd=runner,
                        timeout=10,
                        encoding="utf8",
                        capture_output=True,
                    )
                    if "VLC_PORT 8123" in logs.stdout:
                        break
                    time.sleep(0.1)
                else:
                    raise ValueError("loopback server not ready")
                port = 8123
            else:
                require(mode == "local", "必須明確指定 local")
                process = subprocess.Popen(
                    [sys.executable, "-I", "-B", "-X", "utf8", "vlc_service.py", "0"],
                    cwd=runner,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
                line = process.stdout.readline()
                require(line.startswith("VLC_PORT "), "loopback server not ready")
                port = int(line.split()[-1])
            save(folder / "vlc_link.json", dict(port=port, routes=list(routes)))
            driver = folder / "vlc_driver.cjs"
            save(driver, CLIENT + driver.read_text("utf-8"))
            yield service
        finally:
            if process:
                process.terminate()
                process.wait(timeout=10)
                process.stdout.close()
            if service:
                subprocess.run(
                    [tool("docker"), "rm", "-f", service], cwd=runner, capture_output=True, timeout=15
                )
