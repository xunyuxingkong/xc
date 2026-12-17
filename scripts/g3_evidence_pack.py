"""Create, seal and verify a G3 isolated-import evidence pack (A-N04).

G3 是真实批次进入正式资料根（G4）之前的隔离导入验收。本工具只管理
证据包本身：生成 ``evidence.json`` 骨架、为证据文件登记 SHA256、
校验结构与结论一致性。它不导入批次、不写正式资料根、不读取题目正文；
证据文件应只包含计数、ID、哈希、命令与日志摘要，不包含题干、选项、
答案或解析正文。格式说明见 ``docs/maintenance/g3-evidence-pack.md``。
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
KIND = "g3_evidence_pack"
STATUSES = ("PASS", "FAIL", "NOT_RUN", "BLOCKED")
RUN_ID_PATTERN = re.compile(r"^INT-\d{8}-\d{6}$")
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{7,40}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")

# 与联合验收步骤 G3-01..G3-10 一一对应；标题是验收语义，命令在执行时填写。
CHECKS = (
    ("G3-01", "manifest 和文件校验"),
    ("G3-02", "G1 契约和目标根兼容"),
    ("G3-03", "dry-run 数量可解释"),
    ("G3-04", "apply 仅写入隔离根"),
    ("G3-05", "完整结构校验无未解释错误"),
    ("G3-06", "索引重建与查询一致"),
    ("G3-07", "幂等与冲突拒绝"),
    ("G3-08", "中断和回滚恢复"),
    ("G3-09", "内容抽查一致"),
    ("G3-10", "答案隔离与私有边界安全检查"),
)
CHECK_IDS = tuple(item[0] for item in CHECKS)

COUNT_FIELDS = (
    "papers", "occurrences", "questions", "materials", "groups", "assets",
    "analyses", "strategies", "strategy_links", "variations",
    "expected_slots", "observed_slots", "readable", "trainable", "scorable",
)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_of(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_evidence_path(pack_dir, relative):
    """Resolve an evidence path inside the pack; reject escapes and symlinks."""
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise ValueError("证据路径必须是非空相对路径：%r" % (relative,))
    if "\\" in relative or ":" in relative:
        raise ValueError("证据路径含盘符或反斜杠：%s" % relative)
    candidate = Path(relative)
    if candidate.anchor or ".." in candidate.parts:
        raise ValueError("证据路径越界或为绝对路径：%s" % relative)
    target = pack_dir
    for part in candidate.parts:
        target = target / part
        if target.is_symlink():
            raise ValueError("证据路径是符号链接：%s" % relative)
    resolved = target.resolve()
    base = pack_dir.resolve()
    if resolved != base and base not in resolved.parents:
        raise ValueError("证据路径解析后超出证据包：%s" % relative)
    return target


def skeleton(integration_run_id, agent_a_commit, agent_b_commit, common_head,
             contract_version, batch_ids):
    """Return a fresh NOT_RUN evidence pack; nothing is pre-marked PASS."""
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": KIND,
        "integration_run_id": integration_run_id,
        "created_at": _now(),
        "updated_at": _now(),
        "baseline": {
            "agent_a_commit": agent_a_commit,
            "agent_b_commit": agent_b_commit,
            "common_head": common_head,
            "contract_version": contract_version,
            "contract_package_sha256": "",
            "schema_sha256": "",
            "registry_digest": "",
            "taxonomy_sha256": "",
            "target_root_fingerprint": "",
        },
        "batches": [
            {"batch_id": batch_id, "revision": "", "manifest_sha256": "",
             "source_commit": ""}
            for batch_id in batch_ids
        ],
        "environment": {
            "os": "", "python": "", "pyside6": "", "sqlite": "",
            "qt_platform": "", "machine": "",
        },
        "isolated_root": {
            "path_label": "",
            "fresh": False,
            "formal_root_touched": False,
            "user_db": "isolated-copy",
        },
        "counts": {field: 0 for field in COUNT_FIELDS},
        "snapshots": {
            "before_sha256": "",
            "after_sha256": "",
            "index_revision_before": "",
            "index_revision_after": "",
            "diff_summary": "",
        },
        "rollback": {
            "performed": False,
            "method": "",
            "restored_sha256": "",
            "verified": False,
        },
        "checks": [
            {
                "id": check_id,
                "title": title,
                "status": "NOT_RUN",
                "command": "",
                "started_at": "",
                "finished_at": "",
                "exit_code": None,
                "summary": "尚未执行",
                "evidence": [],
            }
            for check_id, title in CHECKS
        ],
        "signoff": {
            "agent_a": {"name": "", "status": "NOT_RUN", "signed_at": ""},
            "agent_b": {"name": "", "status": "NOT_RUN", "signed_at": ""},
            "integrator": {"name": "", "status": "NOT_RUN", "signed_at": ""},
        },
        "conclusion": "NOT_RUN",
        "notes": [],
    }


def init_pack(output, **kwargs):
    output = Path(output)
    if output.exists() and any(output.iterdir()):
        raise ValueError("输出目录已存在且非空，拒绝覆盖：%s" % output)
    pack = skeleton(**kwargs)
    errors = verify_pack_data(pack, output, require_pass=False, check_files=False)
    if errors:
        raise ValueError("骨架参数不合法：" + "；".join(errors))
    (output / "logs").mkdir(parents=True, exist_ok=True)
    (output / "snapshots").mkdir(parents=True, exist_ok=True)
    write_pack(output, pack)
    return pack


def load_pack(pack_dir):
    path = Path(pack_dir) / "evidence.json"
    return json.loads(path.read_text(encoding="utf-8"))


def write_pack(pack_dir, pack):
    pack["updated_at"] = _now()
    path = Path(pack_dir) / "evidence.json"
    path.write_text(
        json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def seal_pack(pack_dir):
    """Fill sha256/bytes for every listed evidence file that exists."""
    pack_dir = Path(pack_dir)
    pack = load_pack(pack_dir)
    sealed = 0
    for check in pack.get("checks", []):
        for entry in check.get("evidence", []):
            target = safe_evidence_path(pack_dir, entry.get("path", ""))
            if not target.is_file():
                raise ValueError("证据文件不存在，无法封存：%s" % entry.get("path"))
            entry["sha256"] = sha256_of(target)
            entry["bytes"] = target.stat().st_size
            sealed += 1
    write_pack(pack_dir, pack)
    return sealed


def _is_hash(value):
    return isinstance(value, str) and bool(SHA256_PATTERN.match(value))


def _check_hash_field(errors, label, value, required):
    if value in ("", None):
        if required:
            errors.append("%s 未填写" % label)
    elif not _is_hash(value):
        errors.append("%s 不是 64 位小写 SHA256：%r" % (label, value))


def expected_conclusion(checks):
    statuses = [check.get("status") for check in checks]
    if "FAIL" in statuses:
        return "FAIL"
    if "BLOCKED" in statuses:
        return "BLOCKED"
    if "NOT_RUN" in statuses:
        return "NOT_RUN"
    return "PASS"


def verify_pack_data(pack, pack_dir, require_pass=False, check_files=True):
    """Return a list of problems; empty means the pack is consistent."""
    errors = []
    if not isinstance(pack, dict):
        return ["evidence.json 顶层必须是对象"]
    if pack.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version 必须是 %d" % SCHEMA_VERSION)
    if pack.get("kind") != KIND:
        errors.append("kind 必须是 %s" % KIND)
    run_id = pack.get("integration_run_id", "")
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.match(run_id):
        errors.append("integration_run_id 必须形如 INT-YYYYMMDD-HHMMSS：%r" % (run_id,))

    baseline = pack.get("baseline") or {}
    for field in ("agent_a_commit", "agent_b_commit", "common_head"):
        value = baseline.get(field, "")
        if not isinstance(value, str) or not COMMIT_PATTERN.match(value):
            errors.append("baseline.%s 必须是 7-40 位十六进制提交号：%r" % (field, value))
    if not baseline.get("contract_version"):
        errors.append("baseline.contract_version 未填写")
    for field in ("contract_package_sha256", "schema_sha256", "registry_digest",
                  "taxonomy_sha256", "target_root_fingerprint"):
        _check_hash_field(errors, "baseline." + field, baseline.get(field, ""),
                          required=require_pass)

    batches = pack.get("batches")
    if not isinstance(batches, list) or not batches:
        errors.append("batches 必须是非空列表")
        batches = []
    seen_batches = set()
    for batch in batches:
        if not isinstance(batch, dict) or not batch.get("batch_id"):
            errors.append("每个批次必须填写 batch_id")
            continue
        if batch["batch_id"] in seen_batches:
            errors.append("批次重复：%s" % batch["batch_id"])
        seen_batches.add(batch["batch_id"])
        _check_hash_field(errors, "批次 %s manifest_sha256" % batch["batch_id"],
                          batch.get("manifest_sha256", ""), required=require_pass)

    environment = pack.get("environment") or {}
    if require_pass:
        for field in ("os", "python"):
            if not environment.get(field):
                errors.append("environment.%s 未填写" % field)

    isolated = pack.get("isolated_root") or {}
    if isolated.get("formal_root_touched") is not False:
        errors.append("G3 不得触碰正式资料根：isolated_root.formal_root_touched 必须为 false")
    if require_pass and isolated.get("fresh") is not True:
        errors.append("G3 必须使用全新隔离根：isolated_root.fresh 必须为 true")
    if require_pass and not isolated.get("path_label"):
        errors.append("isolated_root.path_label 未填写")

    counts = pack.get("counts") or {}
    for field in COUNT_FIELDS:
        value = counts.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            errors.append("counts.%s 必须是非负整数：%r" % (field, value))
    if isinstance(counts.get("expected_slots"), int) and \
            isinstance(counts.get("observed_slots"), int) and \
            counts["observed_slots"] > counts["expected_slots"]:
        errors.append("counts.observed_slots 不能大于 expected_slots")

    snapshots = pack.get("snapshots") or {}
    _check_hash_field(errors, "snapshots.before_sha256",
                      snapshots.get("before_sha256", ""), required=require_pass)
    _check_hash_field(errors, "snapshots.after_sha256",
                      snapshots.get("after_sha256", ""), required=require_pass)
    if require_pass and not snapshots.get("diff_summary"):
        errors.append("snapshots.diff_summary 未填写")

    rollback = pack.get("rollback") or {}
    _check_hash_field(errors, "rollback.restored_sha256",
                      rollback.get("restored_sha256", ""), required=require_pass)
    if require_pass and rollback.get("performed") is not True:
        errors.append("G3 通过前必须实际执行回滚：rollback.performed 必须为 true")
    if require_pass and rollback.get("verified") is not True:
        errors.append("回滚后必须复核：rollback.verified 必须为 true")

    checks = pack.get("checks")
    if not isinstance(checks, list):
        errors.append("checks 必须是列表")
        checks = []
    ids = [check.get("id") for check in checks if isinstance(check, dict)]
    if sorted(ids) != sorted(CHECK_IDS) or len(ids) != len(set(ids)):
        errors.append("checks 必须恰好包含 G3-01..G3-10 各一项，实际：%s" % (ids,))
    for check in checks:
        if not isinstance(check, dict):
            errors.append("checks 每项必须是对象")
            continue
        check_id = check.get("id", "?")
        status = check.get("status")
        if status not in STATUSES:
            errors.append("%s status 必须是 %s 之一：%r" % (check_id, STATUSES, status))
            continue
        if not check.get("summary"):
            errors.append("%s summary 未填写（NOT_RUN/BLOCKED 也要写原因）" % check_id)
        evidence = check.get("evidence")
        if not isinstance(evidence, list):
            errors.append("%s evidence 必须是列表" % check_id)
            continue
        if status in ("PASS", "FAIL") and not evidence:
            errors.append("%s 为 %s 时必须至少有一份证据文件" % (check_id, status))
        if status == "PASS" and not check.get("command"):
            errors.append("%s 为 PASS 时必须记录实际执行的 command" % check_id)
        for entry in evidence:
            if not isinstance(entry, dict):
                errors.append("%s evidence 每项必须是对象" % check_id)
                continue
            try:
                target = safe_evidence_path(Path(pack_dir), entry.get("path", ""))
            except ValueError as error:
                errors.append("%s %s" % (check_id, error))
                continue
            _check_hash_field(errors, "%s 证据 %s sha256" % (check_id, entry.get("path")),
                              entry.get("sha256", ""), required=(status == "PASS"))
            if check_files:
                if not target.is_file():
                    errors.append("%s 证据文件不存在：%s" % (check_id, entry.get("path")))
                elif _is_hash(entry.get("sha256", "")) and \
                        sha256_of(target) != entry["sha256"]:
                    errors.append("%s 证据哈希不符：%s" % (check_id, entry.get("path")))
                elif isinstance(entry.get("bytes"), int) and \
                        target.stat().st_size != entry["bytes"]:
                    errors.append("%s 证据大小不符：%s" % (check_id, entry.get("path")))

    signoff = pack.get("signoff") or {}
    for role in ("agent_a", "agent_b", "integrator"):
        entry = signoff.get(role) or {}
        if entry.get("status") not in STATUSES:
            errors.append("signoff.%s.status 不合法：%r" % (role, entry.get("status")))
    if require_pass:
        for role in ("agent_a", "agent_b"):
            entry = signoff.get(role) or {}
            if entry.get("status") != "PASS" or not entry.get("name") \
                    or not entry.get("signed_at"):
                errors.append("G3 通过需要 %s 签署 PASS（name/signed_at 齐全）" % role)

    conclusion = pack.get("conclusion")
    if conclusion not in STATUSES:
        errors.append("conclusion 必须是 %s 之一：%r" % (STATUSES, conclusion))
    elif checks and conclusion != expected_conclusion(checks):
        errors.append("conclusion=%s 与 checks 状态推导的 %s 不一致"
                      % (conclusion, expected_conclusion(checks)))
    if require_pass and conclusion != "PASS":
        errors.append("--require-pass 时 conclusion 必须是 PASS，实际 %s" % conclusion)
    return errors


def verify_pack(pack_dir, require_pass=False):
    pack_dir = Path(pack_dir)
    try:
        pack = load_pack(pack_dir)
    except (OSError, ValueError) as error:
        return ["无法读取 evidence.json：%s" % error]
    return verify_pack_data(pack, pack_dir, require_pass=require_pass)


def main(argv=None):
    parser = argparse.ArgumentParser(description="G3 隔离导入证据包（A-N04）")
    sub = parser.add_subparsers(dest="action", required=True)

    init = sub.add_parser("init", help="生成 NOT_RUN 证据包骨架")
    init.add_argument("--output", required=True, type=Path)
    init.add_argument("--integration-run-id", required=True)
    init.add_argument("--agent-a-commit", required=True)
    init.add_argument("--agent-b-commit", required=True)
    init.add_argument("--common-head", required=True)
    init.add_argument("--contract-version", default="G1-D1-R4")
    init.add_argument("--batch-id", action="append", required=True,
                      help="可重复，如 K6-ZT-004")

    seal = sub.add_parser("seal", help="为已列出的证据文件登记 SHA256 与大小")
    seal.add_argument("--pack", required=True, type=Path)

    verify = sub.add_parser("verify", help="校验结构、证据哈希与结论一致性")
    verify.add_argument("--pack", required=True, type=Path)
    verify.add_argument("--require-pass", action="store_true",
                        help="按 G3 通过门槛校验（G4 前置条件）")
    verify.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.action == "init":
            init_pack(
                args.output,
                integration_run_id=args.integration_run_id,
                agent_a_commit=args.agent_a_commit,
                agent_b_commit=args.agent_b_commit,
                common_head=args.common_head,
                contract_version=args.contract_version,
                batch_ids=args.batch_id,
            )
            print("已生成 G3 证据包骨架：%s（全部 NOT_RUN）" % args.output)
            return 0
        if args.action == "seal":
            print("已封存 %d 份证据文件" % seal_pack(args.pack))
            return 0
        errors = verify_pack(args.pack, require_pass=args.require_pass)
    except (OSError, ValueError) as error:
        print("错误：%s" % error, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False))
    elif errors:
        print("G3 证据包校验失败，共 %d 项" % len(errors), file=sys.stderr)
        for error in errors:
            print("  ✗ %s" % error, file=sys.stderr)
    else:
        print("G3 证据包校验通过%s" % ("（满足 G3 通过门槛）" if args.require_pass else ""))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
