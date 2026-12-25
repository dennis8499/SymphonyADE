"""Only execute generated drivers and products in disposable trees. No project build hooks."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from collections import defaultdict
from pathlib import Path

from catalog import digest, local, require, save, strict
from frontends import EXT, native, tool
from instrument import CS_TRACE, JAVA_TRACE, JS_TRACE, PY_TRACE, trace_source
from loopback import linked

IMAGES = {
    "py": "python@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76",
    "cs": "mcr.microsoft.com/dotnet/sdk@sha256:cf3f65c82e25016f002204a1940137934f5a368b4fa7084b6b744b08a4832eff",
    "java": "eclipse-temurin@sha256:a23dfdaf46f0fed2a5332565fe504fc02cfe0149ca68f6a58722ab96020cf68d",
    "js": "node@sha256:d6aa754f16b3197301076f047b5def2f02ea1dbbc2ca920407d46d7ec7f87b20",
}
SHELL = {
    "py": "python -I -B -X utf8 vlc_driver.py",
    "js": "node vlc_driver.cjs",
    "java": "javac -proc:none -encoding UTF-8 -d out @vlc_sources && java -cp out vlctrace.VLogic",
    "cs": "dotnet build vlc.csproj --disable-build-servers --nologo -v:q && dotnet out/vlc.dll",
}
CSPROJ = """<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
<TargetFramework>net10.0</TargetFramework><StartupObject>VLogic</StartupObject>
<OutputType>Exe</OutputType><ImplicitUsings>enable</ImplicitUsings>
<UseAppHost>false</UseAppHost><NuGetAudit>false</NuGetAudit>
<OutputPath>out/</OutputPath><AppendTargetFrameworkToOutputPath>false</AppendTargetFrameworkToOutputPath>
</PropertyGroup></Project>"""
CS_TYPES = {
    "int": "Int32",
    "bool": "Boolean",
    "string": "String",
    "long": "Int64",
    "double": "Double",
    "decimal": "Decimal",
}


def docker_prefix(folder, network=None):
    name = "vlc-" + uuid.uuid4().hex
    args = [
        tool("docker"),
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--read-only",
        "--network=" + ("none" if network is None else "container:" + network),
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=256",
        "--memory=1536m",
        "--user=65534:65534",
        "--cpus=2",
        "--tmpfs",
        "/tmp:rw,exec,size=512m,mode=1777",
        "--mount",
        f"type=bind,src={folder},dst=/src,readonly",
    ]
    return args, name


def invoke(lang, folder, mode, timeout, test=False, network=None):
    command = (
        {
            "py": "python -I -B -X utf8 vlc_tests.py",
            "js": "node --test --test-reporter=tap",
            "java": SHELL["java"].replace("java -cp", "java -ea -cp"),
            "cs": SHELL["cs"],
        }[lang]
        if test
        else SHELL[lang]
    )
    envextra = {
        "DOTNET_NOLOGO": "1",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
        "DOTNET_CLI_HOME": "/tmp",
        "HOME": "/tmp",
        "DOTNET_GENERATE_ASPNET_CERTIFICATE": "false",
    }
    if mode == "docker":
        prefix, name = docker_prefix(folder, network)
        for k, v in envextra.items():
            prefix += ["-e", k + "=" + v]
        try:
            proc = subprocess.run(
                [
                    *prefix,
                    "--entrypoint",
                    "/bin/sh",
                    IMAGES[lang],
                    "-ec",
                    "cd /tmp && mkdir work && cd work && cp -R /src/. . && " + command,
                ],
                capture_output=True,
                encoding="utf8",
                errors="replace",
                timeout=timeout,
                cwd=folder,
            )
        except subprocess.TimeoutExpired:
            subprocess.run([prefix[0], "rm", "-f", name], capture_output=True, timeout=15, cwd=folder)
            raise
    else:
        require(mode == "local", "本機執行須明確指定 local")
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in (
                "PATH",
                "SYSTEMROOT",
                "PATHEXT",
                "WINDIR",
                "COMSPEC",
                "PROGRAMFILES",
                "PROGRAMFILES(X86)",
                "TEMP",
                "TMP",
                "DOTNET_ROOT",
                "LOCALAPPDATA",
                "USERPROFILE",
                "APPDATA",
            )
        }
        env.update(envextra, HOME=str(folder), DOTNET_CLI_HOME=str(folder))
        for cmd in command.split(" && "):
            app, *args = cmd.split()
            proc = subprocess.run(
                [sys.executable if app == "python" else tool(app), *args],
                cwd=folder,
                env=env,
                timeout=timeout,
                capture_output=True,
                encoding="utf8",
                errors="replace",
            )
            if proc.returncode:
                break
    if test:
        return proc.returncode, proc.stdout, proc.stderr
    require(proc.returncode == 0, (proc.stderr or proc.stdout or "執行失敗")[:420])
    return proc.stdout


def driver_java(fn, key, args):
    classes = []
    values = []
    for (_, typ), value in zip(fn["p"], args):
        require(
            typ in ("int", "long", "String", "Integer", "boolean", "Boolean", "double", "Double", "Long"),
            "Java 參數型別",
        )
        classes.append(typ + ".class")
        values.append(
            json.dumps(value, ensure_ascii=False)
            + ("L" if typ in ("long", "Long") and type(value) == int else "")
        )
    name = (fn["package"] + "." if fn["package"] else "") + fn["owner"]
    return (
        "run("
        + ",".join(map(json.dumps, (name, fn["name"], key)))
        + ",new Class<?>[]{"
        + ",".join(classes)
        + "},new Object[]{"
        + ",".join(values)
        + "});"
    )


def stage(folder, root, index, funcs, cases, lang, trace, mutation=None):
    files = defaultdict(list)
    for f in funcs.values():
        if f["lang"] == lang:
            files[f["path"]].append(f)
    js = {}
    names = {}
    for path, info in index["files"].items():
        ext = Path(path).suffix.lower()
        if info["role"] != "product" or (EXT.get(ext) != lang and ext not in (".sql", ".html")):
            continue
        raw = local(root, path).read_bytes()
        require(digest(raw) == info["sha256"], "產品來源已變動")
        src = raw.decode("utf-8-sig")
        if mutation and path == mutation[0]:
            _, a, b, replacement = mutation
            src = src[:a] + replacement + src[b:]
        if trace and files.get(path):
            src = trace_source(src, files[path], lang)
        if lang == "js" and ext in EXT:
            entries = []
            for f in files[path]:
                if not f["direct"] or not re.fullmatch(r"[$\w]+", f["name"]):
                    continue
                owner = f["owner"]
                expr = "new " + owner + "()" if f.get("instance") else owner
                entries.append(
                    '"' + f["id"] + '":(...a)=>' + (expr + "." if owner else "") + f["name"] + "(...a)"
                )
            js[path] = src + "\n;module.exports.__vlc_dispatch__={" + ",".join(entries) + "};\n"
            names[path] = str(Path(path).with_suffix(".js").as_posix())
        else:
            save(local(folder, path), src)

    def write(name, data):
        dest = local(folder, name)
        require(not dest.exists(), f"轉接程式路徑衝突 {name}")
        save(dest, data)

    rows = []
    for key, args in cases.items():
        f = funcs[key.split("/")[0]]
        if lang == "py":
            rows.append([f["path"][:-3].replace("/", "."), f["owner"], f["name"], key, args])
        if lang == "js":
            rows.append([names[f["path"]], key, args])
        if lang == "cs":
            rows.append([f["owner"], f["name"], key, args, [CS_TYPES.get(t, t) for _, t in f["p"]]])
        if lang == "java":
            rows.append(driver_java(f, key, args))
    if lang != "java":
        write("vlc_cases.json", rows)
    if lang == "py":
        write("vlc_driver.py", PY_TRACE)
    if lang == "cs":
        write("vlc.csproj", CSPROJ)
        write("vlc_driver.cs", CS_TRACE)
    if lang == "js":
        for name, text in native("js", js, emit=True).items():
            text = re.sub(
                r"""require\((['"])(\.[^'"]+)\.(?:ts|mts|cts|mjs|cjs|tsx|jsx)\1\)""",
                r"require(\1\2.js\1)",
                text,
            )
            write(names[name], text)
        write("vlc_driver.cjs", JS_TRACE)
    if lang == "java":
        write(
            "vlctrace/VLogic.java", "package vlctrace;\n" + JAVA_TRACE.replace("/*CASES*/", "\n".join(rows))
        )
        files = [p.relative_to(folder).as_posix() for p in folder.rglob("*.java")]
        require(all(not any(c in path for c in '"\r\n') for path in files), "Java 檔名無效")
        write("vlc_sources", "\n".join('"./' + path + '"' for path in files))
        (folder / "out").mkdir()


def run_cases(root, index, funcs, cases, lang, mode, timeout, trace=True, mutation=None):
    with tempfile.TemporaryDirectory(prefix="vlc-full-") as tmp:
        folder = Path(tmp).resolve()
        stage(folder, root, index, funcs, cases, lang, trace, mutation)
        if lang == "js":
            with linked(
                (root, index, funcs), folder, trace, mode, timeout, stage, docker_prefix, IMAGES["py"]
            ) as network:
                output = invoke(lang, folder, mode, timeout, network=network)
        else:
            output = invoke(lang, folder, mode, timeout)
        rows = {}
        for line in output.splitlines():
            if line.startswith("__VLC__"):
                key, events, result = strict(line[7:])
                require(
                    key in cases
                    and key not in rows
                    and isinstance(events, list)
                    and all(isinstance(e, str) for e in events)
                    and isinstance(result, dict)
                    and set(result) in ({"error"}, {"actual"}),
                    "產品回報格式有誤",
                )
                rows[key] = dict(args=cases[key], trace=events, **result)
        require(set(rows) == set(cases), "產品未回報完整案例")
        return rows
