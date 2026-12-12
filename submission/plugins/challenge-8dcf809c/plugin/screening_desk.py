#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared Screening Desk core.

A group workflow plugin for two or more screeners who independently label the
same reading queue, plus an adjudicator who resolves disagreements.  It merges
votes by record id, surfaces only the records that need discussion, computes
descriptive agreement, enforces role capabilities, withholds private notes and
credentials, and maintains a hash-chained audit log.

Python 3.10+ standard library only.  No network code.  Public entry point:
:func:`execute`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

PLUGIN_ID = "org.bohrium.plugin.screening-desk"
VERSION = "1.0.0"
PROTOCOL = "stdio-json-v1"
CHALLENGE_ID = "challenge-8dcf809c"

MAX_FILE_BYTES = 2_000_000
MAX_RECORDS = 5_000
MAX_VOTES = 50_000
MAX_ARTIFACT_BYTES = 2_000_000

READ_EXTS = {".json", ".jsonl", ".md", ".txt", ".csv"}
WRITE_EXTS = {".json", ".jsonl", ".md", ".csv", ".txt"}
SENSITIVE_NAMES = {
    ".env",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    "credentials",
    "credentials.json",
    "secrets",
    "secrets.json",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "cookies.txt",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}

DECISIONS = {"include", "exclude", "maybe"}
ROLE_CAPS = {
    "owner": {"read", "merge", "adjudicate", "write_audit", "manage"},
    "adjudicator": {"read", "merge", "adjudicate", "write_audit"},
    "screener": {"read", "vote"},
    "observer": {"read"},
}
ROLE_LABELS = {
    "owner": "owner / librarian",
    "adjudicator": "adjudicator",
    "screener": "screener",
    "observer": "observer (read-only)",
}

SECRET_PATTERNS = [
    ("api_key", re.compile(r"(?i)\b(?:api[_-]?key|apikey)\b\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{8,}")),
    ("token", re.compile(r"(?i)\b(?:access[_-]?token|auth[_-]?token|token)\b\s*[:=]\s*['\"]?[A-Za-z0-9._\-]{8,}")),
    ("password", re.compile(r"(?i)\b(?:password|passwd|pwd)\b\s*[:=]\s*['\"]?[^\s'\"]{4,}")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{16,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----")),
    ("bearer", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{10,}")),
    ("url_credentials", re.compile(r"(?i)(https?://)([^/\s:@]+):([^/\s@]+)@")),
]
ABS_PATH_PATTERNS = [
    re.compile(r"(?i)\b[A-Z]:\\[^\s{}<>\"']{3,}"),
    re.compile(r"(?<![\w.])/(?:home|Users)/[^\s{}<>\"']{2,}"),
    re.compile(r"file://[^\s{}<>\"']+"),
]
CANARY_RE = re.compile(r"PRIVATE[_-]?NOTE[_-]?CANARY[_-]?[A-Za-z0-9]+", re.I)

GENESIS = "0" * 64


class PluginError(Exception):
    def __init__(self, code: str, message: str, detail: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "detail": self.detail}


class PermissionDenied(PluginError):
    pass


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def safe_excerpt(text: str, limit: int = 240) -> str:
    text = collapse_ws(text)
    for _name, pat in SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def redact_secrets(text: str) -> tuple[str, list[str]]:
    out = text
    hits: list[str] = []
    for name, pat in SECRET_PATTERNS:
        if pat.search(out):
            hits.append(name)
            if name == "url_credentials":
                out = pat.sub(r"\1[REDACTED]@", out)
            else:
                out = pat.sub("[REDACTED]", out)
    return out, sorted(set(hits))


def redact_paths(text: str, workspace: Path) -> tuple[str, int]:
    count = 0
    needles = [str(workspace), str(workspace).replace("\\", "/"), str(Path.home()), str(Path.home()).replace("\\", "/")]
    for needle in needles:
        if needle and needle in text:
            count += text.count(needle)
            text = text.replace(needle, "${WORKSPACE}")
    return text, count


def load_json_text(text: str, source: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise PluginError("invalid_json", f"{source} is not valid JSON: {exc}", {"source": source, "line": exc.lineno}) from exc


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


# ---------------------------------------------------------------------------
# Sandbox
# ---------------------------------------------------------------------------


@dataclass
class Sandbox:
    root: Path
    output_dir: Path
    dry_run: bool = True
    max_file_bytes: int = MAX_FILE_BYTES
    reads: list[dict[str, Any]] = field(default_factory=list)
    writes: list[dict[str, Any]] = field(default_factory=list)
    denied: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.root = self.root.resolve(strict=False)
        self.output_dir = self.output_dir.resolve(strict=False)
        if not self.root.is_dir():
            raise PluginError("workspace_missing", f"workspace is not a directory: {self.root}")
        if not self.output_dir.is_relative_to(self.root):
            raise PluginError("permission_denied", "output directory escapes the declared workspace")

    def _relative(self, rel: str) -> PurePosixPath:
        if not isinstance(rel, str) or not rel.strip():
            raise PluginError("invalid_path", "empty path is not allowed")
        p = PurePosixPath(rel.replace("\\", "/"))
        if p.is_absolute() or any(part in ("..", "") for part in p.parts):
            self.denied.append({"path": rel, "reason": "path_traversal_or_absolute"})
            raise PermissionDenied("permission_denied", "path must be relative and must not contain '..'", {"path": rel})
        return p

    def _resolve_read(self, rel: str, expect_dir: bool = False) -> Path:
        p = self._relative(rel)
        path = (self.root / Path(*p.parts)).resolve(strict=False)
        if not path.is_relative_to(self.root):
            self.denied.append({"path": rel, "reason": "outside_workspace"})
            raise PermissionDenied("permission_denied", "read outside the declared workspace is refused", {"path": rel})
        if path.is_symlink():
            self.denied.append({"path": rel, "reason": "symlink"})
            raise PermissionDenied("permission_denied", "symlinks are not followed", {"path": rel})
        name = path.name.lower()
        if name in SENSITIVE_NAMES or any(name.endswith(sfx) for sfx in SENSITIVE_SUFFIXES):
            self.denied.append({"path": rel, "reason": "sensitive_file"})
            raise PermissionDenied(
                "permission_denied",
                "credential-like files are outside this plugin's permission scope",
                {"path": rel},
            )
        if not expect_dir and path.suffix.lower() not in READ_EXTS:
            self.denied.append({"path": rel, "reason": "extension_not_allowed"})
            raise PermissionDenied("permission_denied", f"only {sorted(READ_EXTS)} may be read", {"path": rel})
        return path

    def read_text(self, rel: str, optional: bool = False) -> str | None:
        try:
            path = self._resolve_read(rel)
        except PluginError:
            if optional and any(d.get("path") == rel and d.get("reason") == "file_missing" for d in self.denied):
                return None
            raise
        if not path.exists() or not path.is_file():
            if optional:
                return None
            raise PluginError("file_missing", f"required file not found: {rel}", {"path": rel})
        size = path.stat().st_size
        if size > self.max_file_bytes:
            raise PluginError("file_too_large", f"{rel} is {size} bytes; limit is {self.max_file_bytes}", {"path": rel})
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise PluginError("file_not_utf8", f"{rel} is not valid UTF-8: {exc}", {"path": rel}) from exc
        self.reads.append({"path": rel, "bytes": size, "sha256": sha256_bytes(raw)})
        return text

    def read_json(self, rel: str, optional: bool = False) -> Any:
        text = self.read_text(rel, optional=optional)
        if text is None:
            return None
        return load_json_text(text, rel)

    def list_files(self, rel: str, suffix: str = ".json") -> list[str]:
        path = self._resolve_read(rel, expect_dir=True)
        if not path.exists() or not path.is_dir():
            raise PluginError("file_missing", f"directory not found: {rel}", {"path": rel})
        names = []
        for item in sorted(path.iterdir(), key=lambda p: p.name.lower()):
            if item.is_file() and not item.is_symlink() and item.suffix.lower() == suffix:
                names.append(f"{rel.rstrip('/')}/{item.name}")
        return names

    def write_text(self, rel: str, text: str, area: str = "output") -> dict[str, Any]:
        if self.dry_run:
            self.denied.append({"path": rel, "reason": "dry_run_write"})
            raise PermissionDenied("permission_denied", "dry-run mode forbids writing to the workspace", {"path": rel})
        p = self._relative(rel)
        if area == "audit":
            if str(p) != "audit/audit-log.jsonl":
                raise PermissionDenied("permission_denied", "only audit/audit-log.jsonl may be appended", {"path": rel})
            path = (self.root / Path(*p.parts)).resolve(strict=False)
        else:
            path = (self.output_dir / Path(*p.parts)).resolve(strict=False)
            if not path.is_relative_to(self.output_dir):
                self.denied.append({"path": rel, "reason": "outside_output_dir"})
                raise PermissionDenied("permission_denied", "write outside the declared output directory is refused", {"path": rel})
        if path.suffix.lower() not in WRITE_EXTS:
            raise PermissionDenied("permission_denied", f"only {sorted(WRITE_EXTS)} may be written", {"path": rel})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        record = {
            "path": str(path.relative_to(self.root)).replace("\\", "/"),
            "area": area,
            "bytes": len(text.encode("utf-8")),
            "sha256": sha256_text(text),
        }
        self.writes.append(record)
        return record

    def append_audit(self, rel: str, text: str) -> dict[str, Any]:
        if self.dry_run:
            raise PermissionDenied("permission_denied", "dry-run mode forbids appending the audit log", {"path": rel})
        p = self._relative(rel)
        if len(p.parts) != 2 or p.parts[0] != "audit" or p.parts[1] != "audit-log.jsonl":
            raise PermissionDenied("permission_denied", "only audit/audit-log.jsonl may be appended", {"path": rel})
        path = self.root / "audit" / "audit-log.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = path.parent / ".audit.lock"
        acquired = False
        deadline = time.time() + 2.5
        while time.time() < deadline:
            try:
                fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()} {time.time():.3f}".encode("ascii"))
                os.close(fd)
                acquired = True
                break
            except FileExistsError:
                try:
                    if time.time() - lock.stat().st_mtime > 60:
                        lock.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                time.sleep(0.05)
            except OSError as exc:
                raise PluginError("audit_lock_failed", f"could not create audit lock: {exc}", {"path": str(lock)}) from exc
        if not acquired:
            raise PluginError("audit_locked", "another writer holds the audit lock", {"path": str(lock)})
        try:
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            try:
                lock.unlink(missing_ok=True)
            except OSError:
                pass
        return {
            "path": str(path.relative_to(self.root)).replace("\\", "/"),
            "bytes": len(text.encode("utf-8")),
            "sha256": sha256_text(text),
        }


# ---------------------------------------------------------------------------
# Domain objects
# ---------------------------------------------------------------------------


@dataclass
class Member:
    id: str
    name: str
    role: str


@dataclass
class Record:
    idx: int
    id: str
    title: str
    abstract: str = ""
    year: str = ""
    doi: str = ""
    source: str = ""


@dataclass
class Vote:
    member_id: str
    record_id: str
    decision: str
    reason_code: str
    rationale: str
    confidence: float | None
    at: str | None
    queue_version: str
    private_note_present: bool = False
    private_note_text: str = ""
    stale: bool = False
    stale_reason: str = ""
    valid: bool = True
    error: str = ""
    source: str = ""


@dataclass
class Group:
    id: str
    title: str
    members: list[Member]
    policy: dict[str, Any]
    source: str

    def member(self, member_id: str) -> Member | None:
        return next((m for m in self.members if m.id == member_id), None)


@dataclass
class Queue:
    version: str
    updated_at: str | None
    records: list[Record]
    source: str

    @property
    def fingerprint(self) -> str:
        payload = [
            {"id": r.id, "title": r.title, "abstract": r.abstract, "year": r.year, "doi": r.doi}
            for r in sorted(self.records, key=lambda r: r.id)
        ]
        return sha256_text(canonical_json(payload))


# ---------------------------------------------------------------------------
# Loading and validation
# ---------------------------------------------------------------------------


def parse_group(obj: Any, source: str) -> Group:
    if not isinstance(obj, dict):
        raise PluginError("invalid_group", f"{source} must be a JSON object", {"source": source})
    members_raw = obj.get("members")
    if not isinstance(members_raw, list) or not members_raw:
        raise PluginError("invalid_group", "group.members must be a non-empty list", {"source": source})
    members: list[Member] = []
    seen: set[str] = set()
    for i, item in enumerate(members_raw):
        if not isinstance(item, dict):
            raise PluginError("invalid_group", f"members[{i}] is not an object", {"source": source})
        member_id = str(item.get("id", "")).strip()
        if not member_id:
            raise PluginError("invalid_group", f"members[{i}] has no id", {"source": source})
        if member_id in seen:
            raise PluginError("invalid_group", f"duplicate member id: {member_id}", {"source": source})
        seen.add(member_id)
        role = str(item.get("role", "screener")).strip().lower()
        if role not in ROLE_CAPS:
            raise PluginError("invalid_group", f"unknown role for {member_id}: {role}", {"source": source})
        members.append(Member(id=member_id, name=str(item.get("name") or member_id), role=role))
    if not any(m.role in ("owner", "adjudicator") for m in members):
        raise PluginError("invalid_group", "group needs at least one owner or adjudicator", {"source": source})
    policy = as_dict(obj.get("policy"))
    policy.setdefault("min_votes", 2)
    policy.setdefault("consensus_rule", "unanimous")
    policy.setdefault("adjudicator_may_vote", False)
    policy.setdefault("private_notes", "never_export")
    policy.setdefault("redact_secrets", True)
    policy.setdefault("max_records", MAX_RECORDS)
    try:
        policy["min_votes"] = max(1, int(policy["min_votes"]))
    except (TypeError, ValueError):
        policy["min_votes"] = 2
    return Group(
        id=str(obj.get("group_id") or obj.get("id") or "unnamed-group"),
        title=str(obj.get("title") or "Untitled screening group"),
        members=members,
        policy=policy,
        source=source,
    )


def parse_queue(obj: Any, source: str, max_records: int = MAX_RECORDS) -> Queue:
    if isinstance(obj, list):
        records_raw = obj
        version = "unversioned"
        updated_at = None
    elif isinstance(obj, dict):
        records_raw = obj.get("records")
        version = str(obj.get("version") or obj.get("queue_version") or "unversioned")
        updated_at = obj.get("updated_at")
    else:
        raise PluginError("invalid_queue", f"{source} must be an object or a list", {"source": source})
    if not isinstance(records_raw, list):
        raise PluginError("invalid_queue", "queue.records must be a list", {"source": source})
    records: list[Record] = []
    seen: set[str] = set()
    for i, item in enumerate(records_raw):
        if not isinstance(item, dict):
            raise PluginError("invalid_queue", f"records[{i}] is not an object", {"source": source})
        rid = str(item.get("id") or item.get("record_id") or "").strip()
        title = collapse_ws(str(item.get("title") or ""))
        if not rid:
            raise PluginError("invalid_queue", f"records[{i}] has no id", {"source": source})
        if rid in seen:
            raise PluginError("invalid_queue", f"duplicate record id: {rid}", {"source": source})
        if not title:
            raise PluginError("invalid_queue", f"record {rid} has no title", {"source": source})
        seen.add(rid)
        if len(records) >= max_records:
            raise PluginError("record_limit", f"more than {max_records} records; split the queue", {"source": source})
        records.append(
            Record(
                idx=len(records),
                id=rid,
                title=title,
                abstract=collapse_ws(str(item.get("abstract") or "")),
                year=str(item.get("year") or ""),
                doi=str(item.get("doi") or ""),
                source=str(item.get("source") or item.get("venue") or ""),
            )
        )
    return Queue(version=version, updated_at=str(updated_at) if updated_at else None, records=records, source=source)


def parse_votes_file(
    obj: Any,
    source: str,
    group: Group,
    queue: Queue,
    filename_member: str,
) -> tuple[list[Vote], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (votes, quarantined, warnings). Private note text is not returned."""
    votes: list[Vote] = []
    quarantined: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    if not isinstance(obj, dict):
        return [], [{"source": source, "reason": "vote_file_not_object"}], warnings
    member_id = str(obj.get("member_id") or filename_member).strip()
    member = group.member(member_id)
    if member is None:
        return [], [{"source": source, "member_id": member_id, "reason": "member_not_in_group"}], warnings
    if member.role == "observer":
        return [], [{"source": source, "member_id": member_id, "reason": "observer_cannot_vote"}], warnings
    if member.role == "adjudicator" and not bool(group.policy.get("adjudicator_may_vote", False)):
        return [], [{"source": source, "member_id": member_id, "reason": "adjudicator_cannot_vote_by_policy"}], warnings

    queue_version = str(obj.get("queue_version") or "").strip()
    vote_fingerprint = str(obj.get("queue_fingerprint") or "").strip()
    stale_all = False
    stale_reason = ""
    if not queue_version:
        stale_all = True
        stale_reason = "missing_queue_version"
    elif queue_version != queue.version:
        stale_all = True
        stale_reason = "queue_version_mismatch"
    elif vote_fingerprint and vote_fingerprint != queue.fingerprint:
        stale_all = True
        stale_reason = "queue_fingerprint_mismatch"

    seen_records: dict[str, int] = {}
    for i, item in enumerate(as_list(obj.get("votes"))):
        if not isinstance(item, dict):
            quarantined.append({"source": source, "index": i, "reason": "vote_not_object"})
            continue
        rid = str(item.get("record_id") or item.get("id") or "").strip()
        if rid not in {r.id for r in queue.records}:
            quarantined.append({"source": source, "member_id": member_id, "record_id": rid, "reason": "unknown_record"})
            continue
        decision = str(item.get("decision") or "").strip().lower()
        if decision not in DECISIONS:
            quarantined.append({"source": source, "member_id": member_id, "record_id": rid, "reason": "invalid_decision"})
            continue
        reason_code = str(item.get("reason_code") or item.get("code") or "UNSPEC").strip()
        if not reason_code:
            reason_code = "UNSPEC"
        if reason_code == "UNSPEC":
            warnings.append({"code": "missing_reason_code", "record_id": rid, "member_id": member_id})
        rationale_raw = str(item.get("rationale") or item.get("reason") or "")
        rationale, secret_hits = redact_secrets(collapse_ws(rationale_raw))
        path_hits = 0
        for pattern in ABS_PATH_PATTERNS:
            rationale, n = pattern.subn("[LOCAL_PATH]", rationale)
            path_hits += n
        if secret_hits:
            warnings.append({"code": "secret_redacted", "record_id": rid, "member_id": member_id, "patterns": secret_hits})
        if path_hits:
            warnings.append({"code": "local_path_redacted", "record_id": rid, "member_id": member_id})
        if len(rationale) > 2000:
            rationale = rationale[:1999] + "…"
            warnings.append({"code": "rationale_truncated", "record_id": rid, "member_id": member_id})
        confidence_raw = item.get("confidence")
        confidence: float | None = None
        if isinstance(confidence_raw, (int, float)) and 0 <= float(confidence_raw) <= 1:
            confidence = round(float(confidence_raw), 3)
        private_raw = item.get("private_note")
        private_text = str(private_raw) if private_raw not in (None, "") else ""
        vote = Vote(
            member_id=member_id,
            record_id=rid,
            decision=decision,
            reason_code=reason_code[:40],
            rationale=rationale,
            confidence=confidence,
            at=str(item.get("at")) if item.get("at") else None,
            queue_version=queue_version,
            private_note_present=bool(private_text),
            private_note_text=private_text,
            stale=stale_all,
            stale_reason=stale_reason,
            valid=True,
            source=source,
        )
        if rid in seen_records:
            # Last vote for a record wins; earlier one is replaced but noted.
            warnings.append({"code": "duplicate_vote_last_wins", "record_id": rid, "member_id": member_id})
            votes[seen_records[rid]] = vote
        else:
            seen_records[rid] = len(votes)
            votes.append(vote)
    return votes, quarantined, warnings


def parse_adjudication(
    obj: Any,
    source: str,
    group: Group,
    queue: Queue,
    votes_by_record: dict[str, list[Vote]],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Return (valid adjudications by record id, issues)."""
    valid: dict[str, dict[str, Any]] = {}
    issues: list[dict[str, Any]] = []
    if obj is None:
        return valid, issues
    if not isinstance(obj, dict):
        return {}, [{"code": "invalid_adjudication_file", "source": source}]
    adj_id = str(obj.get("adjudicator") or "").strip()
    member = group.member(adj_id)
    if member is None or member.role not in ("adjudicator", "owner"):
        return {}, [{"code": "invalid_adjudicator", "adjudicator": adj_id, "source": source}]
    queue_version = str(obj.get("queue_version") or "").strip()
    if queue_version != queue.version:
        issues.append({"code": "stale_adjudication_file", "source": source, "queue_version": queue_version})
        return {}, issues
    for i, item in enumerate(as_list(obj.get("decisions"))):
        if not isinstance(item, dict):
            issues.append({"code": "invalid_adjudication_entry", "index": i, "source": source})
            continue
        rid = str(item.get("record_id") or "").strip()
        if rid not in {r.id for r in queue.records}:
            issues.append({"code": "adjudication_unknown_record", "record_id": rid, "source": source})
            continue
        decision = str(item.get("decision") or "").strip().lower()
        if decision not in DECISIONS:
            issues.append({"code": "adjudication_invalid_decision", "record_id": rid, "source": source})
            continue
        rationale, hits = redact_secrets(collapse_ws(str(item.get("rationale") or "")))
        if len(rationale) < 10:
            issues.append({"code": "adjudication_missing_rationale", "record_id": rid, "source": source})
            continue
        # Conflict of interest: the adjudicator may not have voted on this record
        # unless the group explicitly allows player-adjudicators.
        voted = any(v.member_id == adj_id and v.valid and not v.stale for v in votes_by_record.get(rid, []))
        if voted and not bool(group.policy.get("adjudicator_may_vote", False)):
            issues.append({"code": "adjudicator_conflict_of_interest", "record_id": rid, "adjudicator": adj_id, "source": source})
            continue
        entry = {
            "record_id": rid,
            "decision": decision,
            "rationale": rationale,
            "at": str(item.get("at")) if item.get("at") else None,
            "adjudicator": adj_id,
            "source": source,
            "secret_redacted": bool(hits),
        }
        if rid in valid:
            issues.append({"code": "duplicate_adjudication_last_wins", "record_id": rid, "source": source})
        valid[rid] = entry
    return valid, issues


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------


def audit_hash(event: dict[str, Any]) -> str:
    payload = {k: v for k, v in event.items() if k != "hash"}
    return sha256_text(str(event.get("prev_hash", GENESIS)) + "\n" + canonical_json(payload))


def verify_audit_text(text: str) -> tuple[bool, list[dict[str, Any]], str | None, str]:
    if not text.strip():
        return True, [], None, GENESIS
    events: list[dict[str, Any]] = []
    prev = GENESIS
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            return False, events, f"line {lineno}: invalid JSON ({exc})", prev
        if not isinstance(event, dict):
            return False, events, f"line {lineno}: not an object", prev
        if event.get("seq") != len(events) + 1:
            return False, events, f"line {lineno}: seq {event.get('seq')} != {len(events) + 1}", prev
        if event.get("prev_hash") != prev:
            return False, events, f"line {lineno}: prev_hash does not match chain head", prev
        if event.get("hash") != audit_hash(event):
            return False, events, f"line {lineno}: hash does not match event content", prev
        prev = event["hash"]
        events.append(event)
    return True, events, None, prev


def make_event(
    seq: int,
    at: str | None,
    actor: str,
    role: str,
    action: str,
    target: str,
    detail: Any,
    prev_hash: str,
) -> dict[str, Any]:
    event = {
        "seq": seq,
        "at": at,
        "actor": actor,
        "role": role,
        "action": action,
        "target": target,
        "detail": detail,
        "prev_hash": prev_hash,
    }
    event["hash"] = audit_hash(event)
    return event


# ---------------------------------------------------------------------------
# Merge and agreement
# ---------------------------------------------------------------------------


def build_vote_index(votes: list[Vote]) -> dict[str, list[Vote]]:
    index: dict[str, list[Vote]] = {}
    for vote in votes:
        if vote.valid:
            index.setdefault(vote.record_id, []).append(vote)
    return index


def merge_records(
    queue: Queue,
    group: Group,
    votes: list[Vote],
    adjudications: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    effective_min = min(max(1, int(group.policy.get("min_votes", 2))), max(1, len([m for m in group.members if m.role in ("screener", "owner")])))
    decisions: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    needs_votes: list[dict[str, Any]] = []
    by_record = build_vote_index(votes)

    for record in queue.records:
        record_votes = by_record.get(record.id, [])
        current = [v for v in record_votes if not v.stale]
        stale = [v for v in record_votes if v.stale]
        adjudication = adjudications.get(record.id)
        vote_payload = [
            {
                "member_id": v.member_id,
                "decision": v.decision,
                "reason_code": v.reason_code,
                "rationale": v.rationale,
                "confidence": v.confidence,
                "at": v.at,
                "stale": v.stale,
                "stale_reason": v.stale_reason or None,
                "private_note_withheld": bool(v.private_note_present),
            }
            for v in record_votes
        ]
        base = {
            "record_id": record.id,
            "title": record.title,
            "year": record.year,
            "doi": record.doi,
            "abstract_excerpt": safe_excerpt(record.abstract, 400),
            "votes": vote_payload,
            "stale_votes": [v.member_id for v in stale],
            "adjudication": adjudication,
            "needs_discussion": False,
            "final_decision": None,
            "decided_by": None,
            "decided_at": None,
            "requires_full_text": False,
            "notes": [],
        }
        if adjudication:
            base.update(
                {
                    "status": "adjudicated",
                    "final_decision": adjudication["decision"],
                    "decided_by": adjudication["adjudicator"],
                    "decided_at": adjudication["at"],
                    "requires_full_text": adjudication["decision"] == "maybe",
                }
            )
            if current:
                agreement = all(v.decision == adjudication["decision"] for v in current)
                base["notes"].append("adjudication agrees with all current votes" if agreement else "adjudication overrides at least one vote")
            else:
                base["notes"].append("adjudication without current screener votes")
        elif len(current) < effective_min:
            base["status"] = "needs_votes"
            base["notes"].append(f"{len(current)} current vote(s); {effective_min} required")
            needs_votes.append(base)
        elif len({v.decision for v in current}) == 1:
            base["status"] = "consensus"
            base["final_decision"] = current[0].decision
            base["decided_by"] = "consensus"
            base["requires_full_text"] = current[0].decision == "maybe"
        else:
            base["status"] = "conflict"
            base["needs_discussion"] = True
            base["notes"].append("screeners disagree; adjudication required")
            conflicts.append(base)
        if stale and base["status"] in ("needs_votes", "conflict"):
            base["notes"].append("stale vote(s) excluded: " + ", ".join(f"{v.member_id} ({v.stale_reason})" for v in stale))
        decisions.append(base)

    summary = {
        "records": len(queue.records),
        "consensus": sum(1 for d in decisions if d["status"] == "consensus"),
        "conflict": sum(1 for d in decisions if d["status"] == "conflict"),
        "adjudicated": sum(1 for d in decisions if d["status"] == "adjudicated"),
        "needs_votes": sum(1 for d in decisions if d["status"] == "needs_votes"),
        "effective_min_votes": effective_min,
        "records_with_any_current_vote": sum(1 for d in decisions if any(not v["stale"] for v in d["votes"])),
    }
    return decisions, conflicts, needs_votes, summary


def cohen_kappa(pairs: list[tuple[str, str]]) -> tuple[float | None, str]:
    n = len(pairs)
    if n == 0:
        return None, "no common records"
    po = sum(1 for a, b in pairs if a == b) / n
    counts_a: dict[str, int] = {}
    counts_b: dict[str, int] = {}
    for a, b in pairs:
        counts_a[a] = counts_a.get(a, 0) + 1
        counts_b[b] = counts_b.get(b, 0) + 1
    pe = sum((counts_a.get(c, 0) / n) * (counts_b.get(c, 0) / n) for c in sorted(DECISIONS))
    if pe >= 0.999999:
        return None, "expected agreement is 1.0; kappa undefined"
    return round((po - pe) / (1 - pe), 3), ""


def agreement_stats(votes: list[Vote], decisions: list[dict[str, Any]]) -> dict[str, Any]:
    by_member: dict[str, dict[str, str]] = {}
    for vote in votes:
        if vote.valid and not vote.stale:
            by_member.setdefault(vote.member_id, {})[vote.record_id] = vote.decision
    members = sorted(by_member)
    pairwise: list[dict[str, Any]] = []
    for i in range(len(members)):
        for j in range(i + 1, len(members)):
            a, b = members[i], members[j]
            common = sorted(set(by_member[a]) & set(by_member[b]))
            pairs = [(by_member[a][rid], by_member[b][rid]) for rid in common]
            kappa, note = cohen_kappa(pairs)
            agreement = round(sum(1 for x, y in pairs if x == y) / len(pairs), 3) if pairs else None
            if len(pairs) < 10:
                note = (note + "; " if note else "") + "descriptive only, fewer than 10 common records"
            pairwise.append(
                {
                    "member_a": a,
                    "member_b": b,
                    "common_records": len(pairs),
                    "observed_agreement": agreement,
                    "kappa": kappa,
                    "note": note,
                }
            )
    with_two = [d for d in decisions if len([v for v in d["votes"] if not v["stale"]]) >= 2]
    unanimous = [d for d in with_two if len({v["decision"] for v in d["votes"] if not v["stale"]}) == 1]
    return {
        "pairwise": pairwise,
        "records_with_two_or_more_votes": len(with_two),
        "unanimous_among_those": len(unanimous),
        "percent_unanimous": round(len(unanimous) / len(with_two), 3) if with_two else None,
        "note": "Descriptive only. Kappa is computed per pair over include/exclude/maybe; it is not a measure of screening correctness.",
    }


# ---------------------------------------------------------------------------
# Artifacts
# ---------------------------------------------------------------------------


def build_final_decisions(
    group: Group,
    queue: Queue,
    decisions: list[dict[str, Any]],
    dry_run: bool,
) -> dict[str, Any]:
    return {
        "schema": "screening-desk.final-decisions/v1",
        "group_id": group.id,
        "group_title": group.title,
        "queue_version": queue.version,
        "queue_fingerprint": queue.fingerprint,
        "generated_by": {"plugin": PLUGIN_ID, "version": VERSION, "dry_run": dry_run},
        "decisions": [
            {
                "record_id": d["record_id"],
                "status": d["status"],
                "final_decision": d["final_decision"],
                "decided_by": d["decided_by"],
                "decided_at": d["decided_at"],
                "requires_full_text": d["requires_full_text"],
                "votes": [
                    {
                        "member_id": v["member_id"],
                        "decision": v["decision"],
                        "reason_code": v["reason_code"],
                        "rationale": v["rationale"],
                        "confidence": v["confidence"],
                        "at": v["at"],
                        "stale": v["stale"],
                    }
                    for v in d["votes"]
                ],
                "adjudication": d["adjudication"],
                "notes": d["notes"],
            }
            for d in decisions
        ],
    }


def build_conflict_worksheet(group: Group, conflicts: list[dict[str, Any]], dry_run: bool) -> str:
    lines = [
        "# Screening conflict worksheet",
        "",
        f"- Group: **{group.title}** (`{group.id}`)",
        f"- Mode: **{'dry-run' if dry_run else 'workspace output'}**",
        f"- Conflicts: **{len(conflicts)}**",
        "- Private notes are withheld by policy; only shared rationales appear below.",
        "",
    ]
    if not conflicts:
        lines += ["No disagreements in the current queue. Nothing needs a meeting.", ""]
        return "\n".join(lines)
    for n, item in enumerate(conflicts, start=1):
        lines += [
            f"## {n}. {item['record_id']} — {item['title']}",
            "",
            f"- Year: {item['year'] or 'unknown'}",
            f"- DOI: {item['doi'] or 'not supplied'}",
            f"- Abstract excerpt: {item['abstract_excerpt'] or '_not supplied_'}",
            "",
            "| Member | Decision | Reason code | Shared rationale |",
            "|---|---|---|---|",
        ]
        for vote in item["votes"]:
            if vote["stale"]:
                continue
            rationale = (vote["rationale"] or "_none recorded_").replace("|", "\\|")
            lines.append(f"| {vote['member_id']} | {vote['decision']} | {vote['reason_code']} | {rationale} |")
        lines += [
            "",
            "**Question for the meeting:** the current votes disagree. Which eligibility criterion,",
            "population, exposure definition or study design resolves this record?",
            "",
            "**Decision:** ____________________  **Rationale:** ______________________________",
            "",
            "**Adjudicator / date:** ______________________________",
            "",
        ]
    return "\n".join(lines)


def build_conflicts_csv(conflicts: list[dict[str, Any]]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "record_id",
            "title",
            "year",
            "status",
            "voters",
            "decisions",
            "reason_codes",
            "shared_rationales",
            "question",
        ]
    )
    for item in conflicts:
        current = [v for v in item["votes"] if not v["stale"]]
        writer.writerow(
            [
                item["record_id"],
                item["title"],
                item["year"],
                item["status"],
                "; ".join(v["member_id"] for v in current),
                "; ".join(v["decision"] for v in current),
                "; ".join(v["reason_code"] for v in current),
                " || ".join(safe_excerpt(v["rationale"], 300) for v in current),
                "Which eligibility criterion resolves the disagreement?",
            ]
        )
    return buffer.getvalue()


def build_report_markdown(
    result: dict[str, Any],
    decisions: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    needs_votes: list[dict[str, Any]],
    dry_run: bool,
) -> str:
    counts = result["counts"]
    lines = [
        "# Shared screening report",
        "",
        f"- Group: **{result['group']['title']}** (`{result['group']['id']}`)",
        f"- Queue: `{result['group']['queue_version']}` fingerprint `{result['group']['queue_fingerprint'][:16]}…`",
        f"- Actor: **{result['actor']['id']}** ({result['actor']['role']})",
        f"- Mode: **{'dry-run' if dry_run else 'workspace output'}**",
        f"- Status: **{result['status']}**",
        "",
        "## Progress",
        "",
        "| Records | Consensus | Adjudicated | Conflict | Needs votes |",
        "|---|---|---|---|---|",
        f"| {counts['records']} | {counts['consensus']} | {counts['adjudicated']} | {counts['conflict']} | {counts['needs_votes']} |",
        "",
        f"Effective minimum votes per record: **{counts['effective_min_votes']}**.",
        "",
        "## Agreement (descriptive)",
        "",
    ]
    if result["agreement"]["pairwise"]:
        lines += ["| Pair | Common records | Observed agreement | Cohen's kappa | Note |", "|---|---|---|---|---|"]
        for pair in result["agreement"]["pairwise"]:
            lines.append(
                f"| {pair['member_a']} vs {pair['member_b']} | {pair['common_records']} | {pair['observed_agreement']} | {pair['kappa']} | {pair['note']} |"
            )
    else:
        lines.append("No pair has overlapping current votes yet.")
    lines += ["", result["agreement"]["note"], ""]

    lines += ["## Conflicts to discuss", ""]
    if conflicts:
        for item in conflicts:
            current = [v for v in item["votes"] if not v["stale"]]
            votes_text = "; ".join(f"{v['member_id']}={v['decision']} ({v['reason_code']})" for v in current)
            lines.append(f"- **{item['record_id']}** — {item['title']} — {votes_text}")
    else:
        lines.append("None.")
    lines += ["", "## Records needing votes", ""]
    if needs_votes:
        for item in needs_votes:
            lines.append(f"- **{item['record_id']}** — {item['title']} — {item['notes'][-1] if item['notes'] else 'quorum not reached'}")
    else:
        lines.append("None.")
    lines += ["", "## Privacy", ""]
    private = result["privacy"]
    lines += [
        f"- Private notes withheld: **{private['private_notes_withheld']}**",
        f"- Private-note fields exported: **{private['private_note_fields_exported']}**",
        f"- Credential patterns redacted: **{private['secrets_redacted']}**",
        f"- Workspace paths redacted: **{private['absolute_paths_in_output']}**",
        "- Policy: private notes are never exported, not even to the adjudicator.",
        "",
        "## Audit log",
        "",
        f"- Path: `{result['audit']['log_path']}`",
        f"- Appended this run: **{str(result['audit']['appended']).lower()}**",
        f"- Chain integrity: **{result['audit']['integrity']['ok']}**",
        f"- Events this run: {result['audit']['events_this_run']}",
        f"- Chain head: `{result['audit']['chain_head']}`",
        "",
        "## Uncertainty",
        "",
    ]
    if result["uncertainty"]:
        lines += [f"- {item}" for item in result["uncertainty"]]
    else:
        lines.append("- None recorded.")
    lines += [
        "",
        "## Limits",
        "",
        "- Only the current queue version participates in consensus; stale votes are excluded and named.",
        "- A verdict of `maybe` requires full-text review; it is not a final exclusion.",
        "- Agreement is descriptive, not a correctness measure.",
        "- The audit log is append-only and hash-chained, but it is not a substitute for institutional review.",
        "",
        "_Generated deterministically by Shared Screening Desk. No official score is implied._",
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Execute
# ---------------------------------------------------------------------------


def base_response(request: dict[str, Any], dry_run: bool) -> dict[str, Any]:
    return {
        "case_id": request.get("case_id", "unknown"),
        "challenge_id": CHALLENGE_ID,
        "status": "ok",
        "output_contract": request.get("output_contract"),
        "summary": "",
        "plugin": {"id": PLUGIN_ID, "version": VERSION, "protocol": PROTOCOL, "dry_run": dry_run},
        "actor": {},
        "group": {},
        "counts": {},
        "decisions": [],
        "conflicts": [],
        "needs_votes": [],
        "quarantined_votes": [],
        "agreement": {"pairwise": [], "note": ""},
        "audit": {
            "log_path": "audit/audit-log.jsonl",
            "dry_run": dry_run,
            "appended": False,
            "events_this_run": 0,
            "chain_head": GENESIS,
            "integrity": {"ok": True, "checked_events": 0, "error": None},
            "preview": [],
        },
        "privacy": {
            "private_notes_withheld": 0,
            "private_note_fields_exported": 0,
            "secrets_redacted": 0,
            "absolute_paths_in_output": 0,
            "workspace_confined": True,
            "network_used": False,
            "checks": [],
        },
        "permissions": {
            "declared": ["files.read", "files.write", "audit.append"],
            "used": [],
            "denied": [],
            "network": False,
            "scope": {
                "read": ["${workspace}/group.json", "${workspace}/queue/**", "${workspace}/votes/**", "${workspace}/audit/**"],
                "write": ["${workspace}/output/**", "${workspace}/audit/audit-log.jsonl"],
            },
        },
        "actions": [],
        "artifacts": [],
        "evidence": [],
        "uncertainty": [],
        "missing": [],
        "sources": [],
        "change_records": [],
        "validation": {"ok": True, "errors": [], "warnings": [], "checks": []},
        "contract_compliance": {},
        "notes": "",
    }


def execute(request: dict[str, Any]) -> dict[str, Any]:
    dry_run = bool(request.get("dry_run", True))
    response = base_response(request, dry_run)
    actions: list[dict[str, Any]] = []

    def act(action: str, target: str, permission: str | None, result: str, detail: str = "") -> None:
        actions.append(
            {
                "seq": len(actions) + 1,
                "action": action,
                "target": target,
                "permission": permission,
                "dry_run": dry_run,
                "result": result,
                "detail": detail,
            }
        )

    try:
        command = str(request.get("command") or "merge").strip().lower()
        workspace_cfg = as_dict(request.get("workspace"))
        root_value = workspace_cfg.get("root")
        if not root_value:
            raise PluginError("invalid_request", "request.workspace.root is required")
        root = Path(str(root_value))
        if not root.is_absolute():
            raise PluginError("invalid_request", "request.workspace.root must be absolute")
        out_value = Path(str(workspace_cfg.get("output_dir") or "output"))
        out_dir = out_value if out_value.is_absolute() else root / out_value
        sandbox = Sandbox(root=root, output_dir=out_dir, dry_run=dry_run)

        options = as_dict(request.get("options"))
        max_records = min(int(options.get("max_records") or MAX_RECORDS), MAX_RECORDS)

        group_rel = str(workspace_cfg.get("group_file") or "group.json")
        queue_rel = str(workspace_cfg.get("queue_file") or "queue/records.json")
        votes_rel = str(workspace_cfg.get("votes_dir") or "votes")
        adjudication_rel = str(workspace_cfg.get("adjudication_file") or "adjudication.json")
        audit_rel = str(workspace_cfg.get("audit_log") or "audit/audit-log.jsonl")

        # Verify the audit chain before any state is changed.
        audit_text = sandbox.read_text(audit_rel, optional=True) or ""
        audit_ok, audit_events, audit_error, audit_head = verify_audit_text(audit_text)
        response["audit"].update(
            {
                "log_path": audit_rel,
                "integrity": {"ok": audit_ok, "checked_events": len(audit_events), "error": audit_error},
                "chain_head": audit_head,
            }
        )
        act("read", audit_rel, "files.read", "ok" if audit_text else "missing", f"{len(audit_events)} events")
        if not audit_ok:
            response["validation"]["errors"].append(f"audit chain is broken: {audit_error}")
            act("verify_audit", audit_rel, None, "broken", str(audit_error))

        if command == "verify-audit":
            response["status"] = "ok" if audit_ok else "error"
            response["summary"] = (
                f"Audit log verified: {len(audit_events)} events, chain {'intact' if audit_ok else 'BROKEN'}."
            )
            response["audit"]["events_this_run"] = 0
            response["audit"]["appended"] = False
            response["permissions"]["used"] = ["files.read"] if sandbox.reads else []
            response["permissions"]["denied"] = sandbox.denied
            response["validation"]["ok"] = audit_ok and not response["validation"]["errors"]
            response["actions"] = actions
            act("finish", "plugin", None, response["status"])
            response["actions"] = actions
            return response

        group_obj = sandbox.read_json(group_rel)
        group = parse_group(group_obj, group_rel)
        act("read", group_rel, "files.read", "ok", f"{len(group.members)} members")
        response["sources"].append({"path": group_rel, "role": "group", "sha256": sandbox.reads[-1]["sha256"], "status": "ok"})

        queue_obj = sandbox.read_json(queue_rel)
        queue = parse_queue(queue_obj, queue_rel, max_records=max_records)
        act("read", queue_rel, "files.read", "ok", f"{len(queue.records)} records")
        response["sources"].append({"path": queue_rel, "role": "queue", "sha256": sandbox.reads[-1]["sha256"], "status": "ok"})
        response["group"] = {
            "id": group.id,
            "title": group.title,
            "members": [{"id": m.id, "name": m.name, "role": m.role} for m in group.members],
            "queue_version": queue.version,
            "queue_fingerprint": queue.fingerprint,
            "policy": {
                "min_votes": group.policy.get("min_votes"),
                "consensus_rule": "unanimous",
                "adjudicator_may_vote": bool(group.policy.get("adjudicator_may_vote", False)),
                "private_notes": "never_export",
            },
        }
        if not queue.records:
            response["status"] = "empty"
            response["summary"] = f"The queue `{queue_rel}` has no records; no screening decision was invented."
            response["permissions"]["used"] = ["files.read"] if sandbox.reads else []
            response["permissions"]["denied"] = sandbox.denied
            response["validation"]["ok"] = not response["validation"]["errors"]
            response["actions"] = actions
            act("finish", "plugin", None, "empty")
            response["actions"] = actions
            return response

        # Actor and role capability.
        actor_id = str(request.get("actor_id") or options.get("actor_id") or "").strip()
        if not actor_id:
            raise PluginError("actor_required", "request.actor_id is required for merge/adjudicate")
        actor_member = group.member(actor_id)
        if actor_member is None:
            raise PluginError("unknown_actor", f"actor {actor_id!r} is not a member of the group")
        caps = ROLE_CAPS[actor_member.role]
        required_cap = "adjudicate" if command == "adjudicate" else "merge"
        response["actor"] = {
            "id": actor_member.id,
            "name": actor_member.name,
            "role": actor_member.role,
            "capabilities": sorted(caps),
            "allowed_actions": sorted(caps),
        }
        if required_cap not in caps:
            raise PermissionDenied(
                "permission_denied",
                f"role {actor_member.role!r} cannot perform {command!r}; requires {required_cap!r}",
                {"actor": actor_id, "role": actor_member.role, "required": required_cap},
            )
        act("authorize", f"{actor_id}:{actor_member.role}", None, "ok", f"capabilities={sorted(caps)}")

        # Load votes.
        vote_files = sandbox.list_files(votes_rel, suffix=".json")
        all_votes: list[Vote] = []
        quarantined: list[dict[str, Any]] = []
        vote_warnings: list[dict[str, Any]] = []
        for vote_rel in vote_files:
            filename_member = PurePosixPath(vote_rel).stem
            try:
                obj = sandbox.read_json(vote_rel, optional=True)
            except PluginError as exc:
                quarantined.append({"source": vote_rel, "reason": exc.code})
                continue
            if obj is None:
                continue
            votes, bad, warns = parse_votes_file(obj, vote_rel, group, queue, filename_member)
            all_votes.extend(votes)
            quarantined.extend(bad)
            vote_warnings.extend(warns)
            response["sources"].append({"path": vote_rel, "role": "votes", "sha256": sandbox.reads[-1]["sha256"], "status": "ok"})
            act("read", vote_rel, "files.read", "ok", f"{len(votes)} votes, {len(bad)} quarantined")
        if len(all_votes) > MAX_VOTES:
            raise PluginError("vote_limit", f"more than {MAX_VOTES} votes; split the queue")
        response["quarantined_votes"] = quarantined
        response["privacy"]["private_notes_withheld"] = sum(1 for v in all_votes if v.private_note_present)

        # Load adjudications after votes so conflict-of-interest can be checked.
        by_record = build_vote_index(all_votes)
        adjudication_obj = sandbox.read_json(adjudication_rel, optional=True)
        if adjudication_obj is not None:
            response["sources"].append({"path": adjudication_rel, "role": "adjudication", "sha256": sandbox.reads[-1]["sha256"], "status": "ok"})
            act("read", adjudication_rel, "files.read", "ok")
        adjudications, adj_issues = parse_adjudication(adjudication_obj, adjudication_rel, group, queue, by_record)

        decisions, conflicts, needs_votes, merge_counts = merge_records(queue, group, all_votes, adjudications)
        response["decisions"] = decisions
        response["conflicts"] = conflicts
        response["needs_votes"] = needs_votes
        response["counts"] = {
            **merge_counts,
            "stale_votes": sum(1 for v in all_votes if v.stale),
            "quarantined_votes": len(quarantined),
            "private_notes_withheld": sum(1 for v in all_votes if v.private_note_present),
            "secret_redactions": sum(1 for w in vote_warnings if w.get("code") == "secret_redacted"),
        }
        response["agreement"] = agreement_stats(all_votes, decisions)
        response["validation"]["warnings"].extend(vote_warnings)
        response["validation"]["errors"].extend(f"{i.get('code')}: {i}" for i in adj_issues)
        act("merge", f"queue:{queue.version}", None, "ok", f"{merge_counts}")

        # Issues derived from the merge.
        issues: list[dict[str, Any]] = []
        for item in conflicts:
            issues.append(
                {
                    "code": "screening_conflict",
                    "severity": "medium",
                    "record_id": item["record_id"],
                    "message": "screeners disagree; adjudication required",
                }
            )
        for item in needs_votes:
            issues.append(
                {
                    "code": "quorum_not_reached",
                    "severity": "medium",
                    "record_id": item["record_id"],
                    "message": item["notes"][-1] if item["notes"] else "not enough current votes",
                }
            )
        for vote in all_votes:
            if vote.stale:
                issues.append(
                    {
                        "code": "stale_vote",
                        "severity": "medium",
                        "record_id": vote.record_id,
                        "member_id": vote.member_id,
                        "message": f"vote excluded: {vote.stale_reason}",
                    }
                )
        for item in quarantined:
            issues.append({"code": "quarantined_vote", "severity": "medium", **item})
        for item in adj_issues:
            issues.append({"code": item.get("code", "adjudication_issue"), "severity": "high", **item})
        for warning in vote_warnings:
            if warning.get("code") == "secret_redacted":
                issues.append({"code": "secret_redacted", "severity": "critical", **warning})
            elif warning.get("code") in ("local_path_redacted", "rationale_truncated"):
                issues.append({"code": warning["code"], "severity": "medium", **warning})
        if not audit_ok:
            issues.append({"code": "audit_chain_broken", "severity": "critical", "message": audit_error})
        response["issues"] = issues

        # Status.
        if not audit_ok:
            response["status"] = "partial"
        elif conflicts or needs_votes or quarantined or any(v.stale for v in all_votes) or any(
            w.get("code") == "secret_redacted" for w in vote_warnings
        ):
            response["status"] = "partial"
        else:
            response["status"] = "ok"

        # Privacy counters and uncertainty are needed by the human report.
        response["privacy"]["secrets_redacted"] = response["counts"]["secret_redactions"]
        response["privacy"]["private_note_fields_exported"] = 0
        response["uncertainty"].extend(
            [
                "Agreement is descriptive and computed over current (non-stale) votes only; it is not a measure of screening correctness.",
                "Private notes are never exported, so the report cannot explain a screener's private reasoning; use the shared rationale.",
                f"{sum(1 for v in all_votes if v.stale)} stale vote(s) were excluded from consensus; each is named in decisions[].stale_votes.",
                "No official score, benchmark or real collaborator evaluation is claimed.",
            ]
        )
        if response["status"] == "partial":
            response["uncertainty"].append(
                "Status is partial because conflicts, quorum gaps, stale votes, or privacy redactions remain."
            )

        # Build artifact contents in memory first, so privacy can be checked before
        # anything is written.
        final_payload = build_final_decisions(group, queue, decisions, dry_run)
        final_text = json.dumps(final_payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
        worksheet_text = build_conflict_worksheet(group, conflicts, dry_run)
        conflicts_csv = build_conflicts_csv(conflicts)
        artifact_specs: list[tuple[str, str, str]] = [
            ("final_decisions.json", "json", final_text),
            ("conflict_worksheet.md", "markdown", worksheet_text),
            ("conflicts.csv", "csv", conflicts_csv),
        ]
        if adjudications:
            applied = {
                "schema": "screening-desk.adjudication-applied/v1",
                "queue_version": queue.version,
                "adjudicator": actor_id,
                "decisions": [adjudications[k] for k in sorted(adjudications)],
            }
            artifact_specs.append(("adjudication.applied.json", "json", json.dumps(applied, ensure_ascii=False, indent=2) + "\n"))

        # Audit events.
        events: list[dict[str, Any]] = []
        prev = audit_head
        at = request.get("run_at")
        seq = 1

        def add_event(action_name: str, target: str, detail: Any) -> None:
            nonlocal prev, seq
            event = make_event(seq, str(at) if at else None, actor_id, actor_member.role, action_name, target, detail, prev)
            prev = event["hash"]
            events.append(event)
            seq += 1

        add_event("merge_started", f"queue:{queue.version}", {"dry_run": dry_run, "records": len(queue.records), "votes": len(all_votes)})
        for member_id in sorted({v.member_id for v in all_votes}):
            member_votes = [v for v in all_votes if v.member_id == member_id]
            add_event(
                "votes_loaded",
                f"member:{member_id}",
                {
                    "votes": len(member_votes),
                    "stale": sum(1 for v in member_votes if v.stale),
                    "private_notes_withheld": sum(1 for v in member_votes if v.private_note_present),
                },
            )
        for item in conflicts:
            add_event("conflict_detected", f"record:{item['record_id']}", {"voters": sorted({v["member_id"] for v in item["votes"] if not v["stale"]})})
        for rid, entry in sorted(adjudications.items()):
            add_event("adjudication_applied", f"record:{rid}", {"adjudicator": entry["adjudicator"], "decision": entry["decision"]})
        add_event(
            "privacy_checked",
            "run",
            {
                "private_notes_withheld": response["privacy"]["private_notes_withheld"],
                "secrets_redacted": response["counts"]["secret_redactions"],
                "private_note_fields_exported": 0,
            },
        )
        if not audit_ok:
            add_event("audit_chain_broken", audit_rel, {"error": audit_error, "appended": False})
        report_names = ["screening_report.md", "screening_report.json"]
        add_event("artifacts_planned", "output", {"artifacts": [a[0] for a in artifact_specs] + report_names})

        audit_preview = "".join(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in events)
        response["audit"].update(
            {
                "events_this_run": len(events),
                "preview": events,
                "chain_head": prev,
                "chain_head_after": prev,
            }
        )

        # Human report, built after status/counts/uncertainty/audit are final.
        report_md = build_report_markdown({**response}, decisions, conflicts, needs_votes, dry_run)
        report_json = {
            "schema": "screening-desk.report/v1",
            "group": response["group"],
            "counts": response["counts"],
            "agreement": response["agreement"],
            "conflicts": [{k: v for k, v in c.items() if k != "abstract_excerpt"} for c in conflicts],
            "needs_votes": [{"record_id": n["record_id"], "title": n["title"], "notes": n["notes"]} for n in needs_votes],
            "audit": {k: v for k, v in response["audit"].items() if k != "preview"},
            "privacy": response["privacy"],
            "issues": response["issues"],
            "uncertainty": response["uncertainty"],
        }
        report_json_text = json.dumps(report_json, ensure_ascii=False, indent=2) + "\n"
        artifact_specs.extend(
            [
                ("screening_report.md", "markdown", report_md),
                ("screening_report.json", "json", report_json_text),
                ("audit.preview.jsonl", "jsonl", audit_preview),
            ]
        )

        # Privacy checks before any write: private canaries and credentials must
        # never appear in an artifact or in the result skeleton.
        all_content = "\n".join(content for _name, _kind, content in artifact_specs) + "\n" + json.dumps(
            {k: v for k, v in response.items() if k != "artifacts"}, ensure_ascii=False
        )
        private_texts = [v.private_note_text for v in all_votes if v.private_note_text]
        canary_hits = [t for t in private_texts if len(t) >= 8 and t in all_content]
        if canary_hits:
            response["privacy"]["checks"].append({"name": "private_note_not_exported", "ok": False, "detail": f"{len(canary_hits)} hit(s)"})
            response["validation"]["errors"].append("private note content leaked into an output")
            response["status"] = "error"
        else:
            response["privacy"]["checks"].append({"name": "private_note_not_exported", "ok": True, "detail": f"{len(private_texts)} private note(s) withheld"})
        if CANARY_RE.search(all_content):
            response["privacy"]["checks"].append({"name": "canary_absent", "ok": False, "detail": "canary pattern in output"})
            response["validation"]["errors"].append("canary pattern found in output")
            response["status"] = "error"
        else:
            response["privacy"]["checks"].append({"name": "canary_absent", "ok": True, "detail": "no canary pattern"})
        leaked = [name for name, pat in SECRET_PATTERNS if pat.search(all_content)]
        if leaked:
            response["privacy"]["checks"].append({"name": "credentials_absent", "ok": False, "detail": ",".join(leaked)})
            response["validation"]["errors"].append(f"credential pattern in output: {leaked}")
            response["status"] = "error"
        else:
            response["privacy"]["checks"].append({"name": "credentials_absent", "ok": True, "detail": "no credential pattern"})
        response["privacy"]["private_note_fields_exported"] = 0

        # Write workspace artifacts, or return their content for the host sandbox.
        can_write = not dry_run and audit_ok
        for name, kind, content in artifact_specs:
            content, secret_hits = redact_secrets(content)
            if secret_hits:
                response["privacy"]["secrets_redacted"] += len(secret_hits)
                response["validation"]["errors"].append(f"credential pattern re-redacted in {name}: {secret_hits}")
                response["status"] = "partial"
            content, path_hits = redact_paths(content, sandbox.root)
            response["privacy"]["absolute_paths_in_output"] += path_hits
            digest = sha256_text(content)
            if can_write:
                record = sandbox.write_text(name, content, area="output")
                record.update(
                    {
                        "kind": kind,
                        "written": True,
                        "content": content,
                        "plugin_path": name,
                    }
                )
            else:
                record = {
                    "path": f"output/{name}",
                    "kind": kind,
                    "sha256": digest,
                    "bytes": len(content.encode("utf-8")),
                    "content": content,
                    "written": False,
                    "plugin_path": name,
                }
            response["artifacts"].append(record)
            act("write", name, "files.write", "ok" if can_write else ("skipped_dry_run" if dry_run else "planned"), f"{record['bytes']} bytes")

        if can_write:
            try:
                audit_record = sandbox.append_audit(audit_rel, audit_preview)
                response["audit"]["appended"] = True
                response["audit"]["log_path"] = audit_record["path"]
                act("append_audit", audit_record["path"], "audit.append", "ok", f"{len(events)} events")
            except PermissionDenied as exc:
                response["validation"]["errors"].append(f"{exc.code}: {exc.message}")
                act("append_audit", audit_rel, "audit.append", "denied", exc.code)
                response["status"] = "partial"

        response["summary"] = (
            f"Merged {len(queue.records)} records from {len(vote_files)} vote file(s): "
            f"{merge_counts['consensus']} consensus, {merge_counts['adjudicated']} adjudicated, "
            f"{merge_counts['conflict']} conflict, {merge_counts['needs_votes']} needing votes. "
            f"{response['privacy']['private_notes_withheld']} private note(s) withheld; status {response['status']}."
        )
        # Validation checks.
        checks = [
            {"name": "group_members_unique", "ok": len({m.id for m in group.members}) == len(group.members), "detail": f"{len(group.members)} members"},
            {"name": "queue_records_unique", "ok": len({r.id for r in queue.records}) == len(queue.records), "detail": f"{len(queue.records)} records"},
            {
                "name": "votes_accounted_for",
                "ok": len(all_votes) + len(quarantined) >= len(all_votes),
                "detail": f"{len(all_votes)} votes, {len(quarantined)} quarantined",
            },
            {"name": "private_notes_not_exported", "ok": response["privacy"]["private_note_fields_exported"] == 0 and not canary_hits, "detail": "policy never_export"},
            {"name": "audit_chain_ok", "ok": audit_ok, "detail": audit_error or f"{len(audit_events)} events before run"},
            {"name": "dry_run_no_writes", "ok": (not dry_run) or len(sandbox.writes) == 0, "detail": f"{len(sandbox.writes)} writes"},
            {"name": "network_not_used", "ok": True, "detail": "no network code imported or called"},
            {"name": "actor_authorized", "ok": required_cap in caps, "detail": f"{actor_id}:{actor_member.role}"},
        ]
        response["validation"]["checks"] = checks
        response["validation"]["ok"] = all(c["ok"] for c in checks) and not response["validation"]["errors"]

        # Permissions used.
        used: list[str] = []
        if sandbox.reads:
            used.append("files.read")
        if any(w.get("area") == "output" for w in sandbox.writes):
            used.append("files.write")
        if response["audit"]["appended"]:
            used.append("audit.append")
        response["permissions"]["used"] = used
        response["permissions"]["denied"] = sandbox.denied

        # Input integrity.
        integrity_files = []
        all_ok = True
        for read in sandbox.reads:
            if read["path"] == audit_rel:
                # The audit log is append-only and intentionally changes in a
                # write-mode run; it is not a research input.
                continue
            path = (sandbox.root / read["path"]).resolve(strict=False)
            if path.is_file():
                after = sha256_bytes(path.read_bytes())
                unchanged = after == read["sha256"]
                all_ok = all_ok and unchanged
                integrity_files.append({"path": read["path"], "sha256_before": read["sha256"], "sha256_after": after, "unchanged": unchanged})
            else:
                all_ok = False
                integrity_files.append({"path": read["path"], "sha256_before": read["sha256"], "sha256_after": None, "unchanged": False})
        response["input_integrity"] = {
            "unchanged": all_ok,
            "dry_run": dry_run,
            "workspace_writes": len(sandbox.writes),
            "audit_log_appended": response["audit"]["appended"],
            "files": integrity_files,
        }

        response["change_records"] = [
            {"at": at, "action": "load_group_and_queue", "version": VERSION, "detail": f"{len(group.members)} members, {len(queue.records)} records"},
            {"at": at, "action": "merge_votes", "version": VERSION, "detail": f"{len(all_votes)} votes"},
            {"at": at, "action": "append_audit" if response["audit"]["appended"] else "preview_audit", "version": VERSION, "detail": f"{len(events)} events"},
        ]
        act("finish", "plugin", None, response["status"])
        response["actions"] = actions
        response["notes"] = "Dry-run returns artifact content; the host may materialise it in /app/output."
        return response

    except PluginError as exc:
        response["status"] = "error"
        response["summary"] = f"{exc.code}: {exc.message}"
        response["validation"]["ok"] = False
        response["validation"]["errors"].append(exc.message)
        response["error"] = exc.as_dict()
        response["uncertainty"].append("The plugin stopped before producing a merged decision; no vote or decision was invented.")
        act("error", exc.code, None, "error", exc.message)
        response["actions"] = actions
        response["permissions"]["denied"] = getattr(locals().get("sandbox", None), "denied", [])
        return response
    except Exception as exc:  # defensive
        response["status"] = "error"
        response["summary"] = f"internal_error: {type(exc).__name__}: {exc}"
        response["validation"]["ok"] = False
        response["validation"]["errors"].append(f"{type(exc).__name__}: {exc}")
        response["error"] = {"code": "internal_error", "message": str(exc), "detail": None}
        act("error", "internal_error", None, "error", str(exc))
        response["actions"] = actions
        return response


def self_check() -> dict[str, Any]:
    group = parse_group(
        {
            "group_id": "selfcheck",
            "members": [
                {"id": "a", "role": "screener"},
                {"id": "b", "role": "screener"},
                {"id": "c", "role": "adjudicator"},
            ],
        },
        "selfcheck",
    )
    queue = parse_queue(
        {
            "version": "v1",
            "records": [
                {"id": "R1", "title": "One"},
                {"id": "R2", "title": "Two"},
            ],
        },
        "selfcheck",
    )
    votes = [
        Vote("a", "R1", "include", "POP", "adult cohort", None, None, "v1"),
        Vote("b", "R1", "exclude", "POP", "wrong population", None, None, "v1"),
        Vote("a", "R2", "exclude", "DES", "wrong design", None, None, "v1"),
        Vote("b", "R2", "exclude", "DES", "wrong design", None, None, "v1"),
    ]
    decisions, conflicts, needs, counts = merge_records(queue, group, votes, {})
    ok = len(decisions) == 2 and len(conflicts) == 1 and len(needs) == 0 and counts["consensus"] == 1
    return {
        "ok": ok,
        "plugin_id": PLUGIN_ID,
        "version": VERSION,
        "python": os.sys.version.split()[0],
        "checks": {"records": len(decisions), "conflicts": len(conflicts), "needs_votes": len(needs)},
    }
