"""Pre-development observations. Only the explicit baseline command runs project code."""
from __future__ import annotations

from datetime import datetime, timezone

import product_results
from delivery import archive, run_product
from reconcile import require, read_json
from report import encode, file_hash, write
from workspace import SNAPSHOT_VERSION, child, fields, hash_object, matches, rows, snapshot, validate_command


def receipt_path(work, key):
    return child(work, f"evidence/baseline-{key}.json")


def measure(work):
    """May run during context discovery, before tasks and acceptance are written."""
    plan = read_json(child(work, "plan.json"))
    require(plan.get("version") == 6, "現況驗證需要 v6 工作")
    repos = rows(plan, "repos")
    roots = {key: child(work.parents[2], r["path"], dot=True) for key, r in repos.items()}
    for key, repo in repos.items():
        require(roots[key].is_dir(), f"{key} Repo 不存在")
        spec = repo.get("baseline", {})
        require(isinstance(spec, dict) and spec.get("kind") in ("local", "record", "new"),
                f"{key} 請先選擇基準方式")
        if spec["kind"] == "local":
            fields(spec, "method")
            validate_command(spec, key)
    initial = snapshot(roots, plan)
    results = {}
    for key, repo in repos.items():
        spec = repo["baseline"]
        revision = hash_object(initial[key])
        row = dict(revision=revision, kind=spec["kind"], snapshot_version=SNAPSHOT_VERSION)
        results[key] = row
        if spec["kind"] != "local":
            continue
        proof = receipt_path(work, key)
        proof.parent.mkdir(exist_ok=True)
        if proof.exists():
            old = read_json(proof)
            require(old.get("repo") == key and old.get("kind") == "local" and "time" in old,
                    f"基準檔已有其他內容，請先保存 {proof.name}")
            archive(work, "evidence", old)
        row.update(run_product(spec, roots[key], baseline=True))
        if snapshot(roots, plan) != initial or read_json(child(work, "plan.json")) != plan:
            row.update(result="UNVERIFIED", reason="基準執行中輸入變動")
        receipt = dict(repo=key, command=spec, **row, time=datetime.now(timezone.utc).isoformat())
        archive(work, "evidence", receipt)
        write(proof, encode(receipt))
        if row["result"] != "PASS":
            return row["result"], results
    return "MEASURED", results


def check_baselines(work, plan, ledger, origin):
    """Bind observations to the original product, including consumer-only repositories."""
    result = {}
    if plan["version"] < 2:
        return result
    for key, repo in rows(plan, "repos").items():
        spec = repo.get("baseline")
        require(isinstance(spec, dict), f"{key} 缺少現況基準")
        kind = spec.get("kind")
        # During replanning, files already changed by this task are not the old behaviour.
        revision = hash_object(origin[key])
        if kind == "new":
            fields(spec, "reason")
            paths = [p for t in plan["tasks"] if t["repo"] == key for p in t["paths"]]
            root = child(work.parents[2], repo["path"], dot=True)
            prior_sources = [(work / s).resolve() for s in ledger["sources"]]
            scaffold = {".gitignore", ".gitattributes", ".editorconfig", "license", "license.txt",
                        "readme", "readme.md", "readme.txt", "agents.md"}
            inputs = set()
            if plan["version"] == 6:
                for entry in read_json(child(work, "request.json"))["sources"]:
                    if entry.get("path") and entry["kind"] in ("md", "markdown", "txt", "pdf", "docx"):
                        file = child(work.parents[2], entry["path"])
                        if file.is_relative_to(root):
                            inputs.add(file.relative_to(root).as_posix())
            require(ledger["kind"] == "feature" and repo["mode"] == "change"
                    and all(p.lower() in scaffold or p in inputs for p in origin[key])
                    and not any(matches(p, paths) for p in origin[key])
                    and not any(s.is_relative_to(root) and not s.is_relative_to(work) for s in prior_sources),
                    f"{key} 有既有行為，請提供可核對的基準")
            result[key] = dict(kind=kind, summary=spec["reason"])
        elif kind == "record":
            fields(spec, "file", "revision", "sha256", "method", "observed", "reason")
            path = child(work, spec["file"])
            require(spec["file"].startswith("evidence/") and spec["file"] in ledger["sources"]
                    and path.is_file() and path.stat().st_size and file_hash(path) == spec["sha256"],
                    f"{key} 基準實證不存在、未列入來源或內容不符")
            require(spec["revision"] == revision, f"{key} 基準實證版本不符，請重新核對 {revision}")
            result[key] = dict(kind=kind, revision=revision, sha256=spec["sha256"],
                               summary=f"{spec['method']}　{spec['observed']}（未本機重跑，{spec['reason']}）")
        elif kind == "local":
            fields(spec, "method")
            validate_command(spec, key)
            path = receipt_path(work, key)
            require(path.is_file(), f"{key} 尚未執行 baseline")
            proof = read_json(path)
            digest = file_hash(path)
            saved = child(work, f"evidence/{digest}.json")
            require(proof["repo"] == key and proof["command"] == spec and proof["revision"] == revision
                    and proof["result"] == "PASS" and proof["exit"] == 0 and proof["success_match"]
                    and proof["observed"] and saved.is_file() and file_hash(saved) == digest
                    and proof["count"] >= spec.get("minimum", 1) and proof["output_sha256"],
                    f"{key} 基準異動、缺證或失敗，請重新執行 baseline")
            if spec.get("report"):
                product_results.confirm(spec, proof)
            result[key] = dict(kind=kind, revision=revision, sha256=digest,
                               summary=f"{spec['method']}　{' / '.join(proof['observed'])}，{proof['time']}")
        else:
            raise ValueError(f"{key} 缺少基準，請指定 local、record 或 new")
    return result


def confirm_baselines(work, frozen):
    for key, proof in frozen.get("baselines", {}).items():
        if proof["kind"] == "local":
            saved = child(work, f"evidence/{proof['sha256']}.json")
            require(file_hash(receipt_path(work, key)) == proof["sha256"] == file_hash(saved),
                    f"{key} 基準已更新，請重審計畫")
        elif proof["kind"] == "record":
            repo = rows(frozen["plan"], "repos")[key]
            require(file_hash(child(work, repo["baseline"]["file"])) == proof["sha256"],
                    f"{key} 基準實證已更新，請重審計畫")
