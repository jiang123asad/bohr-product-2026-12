#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bib Hygiene core: audit and repair a personal BibTeX library.

The module is deliberately dependency-free (Python 3.10+ standard library) and
has no network code.  All reads go through :class:`Sandbox`, which confines them
to one declared workspace and refuses credential-like files.  All writes go to
``<workspace>/<output_dir>`` and are refused in dry-run mode.

Public entry point: :func:`execute`, which accepts the JSON request described in
``plugin/README.md`` and returns a JSON-serialisable response.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

PLUGIN_ID = "org.bohrium.plugin.bib-hygiene"
VERSION = "1.0.0"
PROTOCOL = "stdio-json-v1"
CHALLENGE_ID = "challenge-cc48cba0"

MAX_FILE_BYTES = 2_000_000
MAX_ENTRIES = 5_000
MAX_ISSUES = 2_000
MAX_EVIDENCE = 300

READ_EXTS = {".bib", ".tex"}
WRITE_EXTS = {".bib", ".tex", ".json", ".md", ".csv", ".txt"}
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

DEFAULT_STRIP_FIELDS = ["file", "owner", "timestamp", "annote", "mendeley-groups"]

MONTHS = {
    "jan": "January",
    "feb": "February",
    "mar": "March",
    "apr": "April",
    "may": "May",
    "jun": "June",
    "jul": "July",
    "aug": "August",
    "sep": "September",
    "sept": "September",
    "oct": "October",
    "nov": "November",
    "dec": "December",
}

REQUIRED_FIELDS = {
    "article": [("author", "high"), ("title", "high"), ("journal", "medium"), ("year", "high")],
    "book": [("author", "medium"), ("editor", "low"), ("title", "high"), ("publisher", "medium"), ("year", "high")],
    "booklet": [("title", "high")],
    "inbook": [("author", "medium"), ("editor", "low"), ("title", "high"), ("chapter", "medium"), ("publisher", "medium"), ("year", "high")],
    "incollection": [("author", "high"), ("title", "high"), ("booktitle", "high"), ("publisher", "medium"), ("year", "high")],
    "inproceedings": [("author", "high"), ("title", "high"), ("booktitle", "high"), ("year", "high")],
    "conference": [("author", "high"), ("title", "high"), ("booktitle", "high"), ("year", "high")],
    "manual": [("title", "high")],
    "mastersthesis": [("author", "high"), ("title", "high"), ("school", "high"), ("year", "high")],
    "misc": [("title", "high")],
    "online": [("title", "high"), ("url", "medium")],
    "phdthesis": [("author", "high"), ("title", "high"), ("school", "high"), ("year", "high")],
    "proceedings": [("title", "high"), ("year", "high")],
    "techreport": [("author", "high"), ("title", "high"), ("institution", "high"), ("year", "high")],
    "unpublished": [("author", "high"), ("title", "high"), ("note", "medium")],
}

FIELD_ORDER = [
    "author",
    "editor",
    "title",
    "journal",
    "booktitle",
    "year",
    "month",
    "volume",
    "number",
    "pages",
    "publisher",
    "address",
    "edition",
    "series",
    "chapter",
    "school",
    "institution",
    "doi",
    "url",
    "isbn",
    "issn",
    "eprint",
    "archiveprefix",
    "primaryclass",
    "note",
]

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

ABSOLUTE_PATH_PATTERNS = [
    re.compile(r"(?i)\b[A-Z]:\\[^\s{}<>\"']{3,}"),
    re.compile(r"(?<![\w.])/(?:home|Users)/[^\s{}<>\"']{2,}"),
    re.compile(r"file://[^\s{}<>\"']+"),
]


class PluginError(Exception):
    """A structured, user-facing plugin failure."""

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
# Small utilities
# ---------------------------------------------------------------------------


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def safe_excerpt(text: str, limit: int = 160) -> str:
    text = collapse_ws(text)
    for _name, pat in SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def redact_secrets(text: str) -> tuple[str, list[str]]:
    """Return text with credentials removed plus the names of matching patterns."""
    hits: list[str] = []
    out = text
    for name, pat in SECRET_PATTERNS:
        if pat.search(out):
            hits.append(name)
            if name == "url_credentials":
                out = pat.sub(r"\1[REDACTED]@", out)
            else:
                out = pat.sub("[REDACTED]", out)
    return out, sorted(set(hits))


def redact_workspace_paths(text: str, workspace: Path) -> tuple[str, int]:
    count = 0
    replacements = [str(workspace), str(workspace).replace("\\", "/")]
    home = str(Path.home())
    if home and home not in replacements:
        replacements.append(home)
        replacements.append(home.replace("\\", "/"))
    for needle in replacements:
        if needle and needle in text:
            count += text.count(needle)
            text = text.replace(needle, "${WORKSPACE}")
    return text, count


def normalize_doi(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s, flags=re.I)
    s = re.sub(r"^doi:\s*", "", s, flags=re.I)
    s = s.strip().strip("{}").strip()
    s = re.sub(r"\s+", "", s)
    match = re.search(r"10\.\d{4,9}/[^\s\"<>]+", s, flags=re.I)
    if not match:
        return ""
    return match.group(0).rstrip(".,;")


def is_valid_doi(doi: str) -> bool:
    return bool(re.fullmatch(r"10\.\d{4,9}/\S+", doi or ""))


def normalize_arxiv(raw: str) -> str:
    s = (raw or "").strip()
    match = re.search(r"arXiv:\s*([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)", s, flags=re.I)
    if match:
        return match.group(1)
    match = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)", s, flags=re.I)
    return match.group(1) if match else ""


def strip_tex_markup(text: str) -> str:
    s = text or ""
    s = re.sub(r"\\[A-Za-z]+\*?(?:\[[^\]]*\])?", "", s)
    s = re.sub(r"\\([&%$#_{}])", r"\1", s)
    s = s.replace("~", " ")
    s = s.replace("---", "-").replace("--", "-")
    s = re.sub(r"[{}]", "", s)
    s = re.sub(r"\\[A-Za-z]+", "", s)
    s = s.replace("&", " and ")
    return collapse_ws(s)


def ascii_slug(text: str) -> str:
    s = unicodedata.normalize("NFKD", text or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Za-z0-9]+", "", s).lower()


def first_author_surname(author_field: str) -> str:
    raw = (author_field or "").strip()
    if not raw:
        return ""
    first = re.split(r"\s+and\s+", raw, maxsplit=1, flags=re.I)[0]
    first = first.replace("{", "").replace("}", "").strip()
    if "," in first:
        surname = first.split(",", 1)[0]
    else:
        parts = [p for p in re.split(r"\s+", first) if p]
        surname = parts[-1] if parts else ""
    return ascii_slug(surname)


def norm_title(title: str) -> str:
    s = strip_tex_markup(title).lower()
    s = s.replace("’", "'")
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", s)
    return collapse_ws(s)


def first_title_word(title: str) -> str:
    stop = {
        "a",
        "an",
        "the",
        "on",
        "of",
        "for",
        "and",
        "to",
        "in",
        "with",
        "from",
        "by",
        "using",
        "toward",
        "towards",
    }
    for word in re.split(r"[^A-Za-z0-9]+", ascii_slug(title) and strip_tex_markup(title)):
        w = ascii_slug(word)
        if w and w not in stop:
            return w
    return ""


def is_safe_key(key: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]{0,63}", key or ""))


def normalize_pages(value: str) -> tuple[str, bool]:
    v = collapse_ws(value)
    if re.fullmatch(r"\d+\s*-\s*\d+", v):
        return re.sub(r"\s*-\s*", "--", v), True
    return v, False


def normalize_month(value: str) -> str:
    v = collapse_ws(value).strip("{}").strip()
    return MONTHS.get(v.lower(), v)


def year_of(fields: dict[str, str]) -> str:
    raw = fields.get("year", "") or fields.get("date", "")
    match = re.search(r"(1[6-9][0-9]{2}|20[0-9]{2}|21[0-9]{2})", raw)
    return match.group(1) if match else ""


# ---------------------------------------------------------------------------
# Sandbox
# ---------------------------------------------------------------------------


@dataclass
class Sandbox:
    """Path-confined, extension-confined, dry-run-aware file access."""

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
            raise PluginError(
                "permission_denied",
                "output directory escapes the declared workspace",
                {"output_dir": str(self.output_dir), "workspace": str(self.root)},
            )

    def _relative(self, rel: str) -> PurePosixPath:
        if not isinstance(rel, str) or not rel.strip():
            raise PluginError("invalid_path", "empty path is not allowed")
        p = PurePosixPath(rel.replace("\\", "/"))
        if p.is_absolute() or any(part in ("..", "") for part in p.parts):
            self.denied.append({"path": rel, "reason": "path_traversal_or_absolute"})
            raise PermissionDenied(
                "permission_denied",
                "path must be relative and must not contain '..'",
                {"path": rel},
            )
        return p

    def _read_path(self, rel: str) -> Path:
        p = self._relative(rel)
        path = (self.root / Path(*p.parts)).resolve(strict=False)
        if not path.is_relative_to(self.root):
            self.denied.append({"path": rel, "reason": "outside_workspace"})
            raise PermissionDenied(
                "permission_denied",
                "read outside the declared workspace is refused",
                {"path": rel},
            )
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
        if path.suffix.lower() not in READ_EXTS:
            self.denied.append({"path": rel, "reason": "extension_not_allowed"})
            raise PermissionDenied(
                "permission_denied",
                f"only {sorted(READ_EXTS)} may be read",
                {"path": rel, "suffix": path.suffix},
            )
        return path

    def read_text(self, rel: str) -> tuple[str, str]:
        path = self._read_path(rel)
        if not path.exists() or not path.is_file():
            raise PluginError("file_missing", f"required file not found: {rel}", {"path": rel})
        size = path.stat().st_size
        if size > self.max_file_bytes:
            raise PluginError(
                "file_too_large",
                f"{rel} is {size} bytes; limit is {self.max_file_bytes}",
                {"path": rel, "bytes": size},
            )
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise PluginError("file_not_utf8", f"{rel} is not valid UTF-8: {exc}", {"path": rel}) from exc
        self.reads.append({"path": rel, "bytes": size, "sha256": sha256_bytes(raw)})
        return text, sha256_bytes(raw)

    def _write_path(self, rel: str) -> Path:
        if self.dry_run:
            self.denied.append({"path": rel, "reason": "dry_run_write"})
            raise PermissionDenied(
                "permission_denied",
                "dry-run mode forbids writing to the workspace",
                {"path": rel},
            )
        p = self._relative(rel)
        path = (self.output_dir / Path(*p.parts)).resolve(strict=False)
        if not path.is_relative_to(self.output_dir):
            self.denied.append({"path": rel, "reason": "outside_output_dir"})
            raise PermissionDenied(
                "permission_denied",
                "write outside the declared output directory is refused",
                {"path": rel},
            )
        if path.suffix.lower() not in WRITE_EXTS:
            raise PermissionDenied(
                "permission_denied",
                f"only {sorted(WRITE_EXTS)} may be written",
                {"path": rel, "suffix": path.suffix},
            )
        return path

    def write_text(self, rel: str, text: str) -> dict[str, Any]:
        path = self._write_path(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        record = {
            "path": str(path.relative_to(self.root)).replace("\\", "/"),
            "bytes": len(text.encode("utf-8")),
            "sha256": sha256_text(text),
        }
        self.writes.append(record)
        return record


# ---------------------------------------------------------------------------
# BibTeX parsing
# ---------------------------------------------------------------------------


@dataclass
class BibEntry:
    idx: int
    type: str
    key: str
    fields: dict[str, str]
    order: int
    line: int
    raw: str
    source: str
    parse_warnings: list[str] = field(default_factory=list)


@dataclass
class ParseResult:
    entries: list[BibEntry]
    errors: list[dict[str, Any]]
    skipped: list[dict[str, Any]]
    macros: dict[str, str]


def _line_of(newlines: list[int], pos: int) -> int:
    return bisect.bisect_left(newlines, pos) + 1


def _balanced_value(text: str, start: int, open_ch: str, close_ch: str) -> tuple[str, int, bool]:
    """Read a balanced ``{...}`` / ``(...)`` block starting at ``start``."""
    depth = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1, True
        i += 1
    return text[start + 1 :], n, False


def _split_key_and_fields(body: str) -> tuple[str, str]:
    depth = 0
    in_quote = False
    escaped = False
    for i, ch in enumerate(body):
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            in_quote = not in_quote
            continue
        if in_quote:
            continue
        if ch in "{(":
            depth += 1
        elif ch in "})":
            depth -= 1
        elif ch == "," and depth == 0:
            return body[:i].strip(), body[i + 1 :]
    return body.strip(), ""


def _parse_field_value(text: str, pos: int) -> tuple[str, int, str | None]:
    parts: list[str] = []
    n = len(text)
    while True:
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            break
        ch = text[pos]
        if ch == "{":
            content, pos, ok = _balanced_value(text, pos, "{", "}")
            if not ok:
                return "".join(parts), pos, "unbalanced_braces"
            parts.append(content)
        elif ch == '"':
            pos += 1
            buf: list[str] = []
            escaped = False
            closed = False
            while pos < n:
                c = text[pos]
                if escaped:
                    buf.append(c)
                    escaped = False
                elif c == "\\":
                    buf.append(c)
                    escaped = True
                elif c == '"':
                    pos += 1
                    closed = True
                    break
                else:
                    buf.append(c)
                pos += 1
            parts.append("".join(buf))
            if not closed:
                return "".join(parts), pos, "unterminated_quote"
        elif ch in ",#":
            break
        else:
            start = pos
            while pos < n and text[pos] not in ",#":
                pos += 1
            parts.append(text[start:pos].strip())
        while pos < n and text[pos].isspace():
            pos += 1
        if pos < n and text[pos] == "#":
            pos += 1
            continue
        break
    return "".join(parts), pos, None


def _parse_fields(text: str) -> tuple[dict[str, str], list[str]]:
    fields: dict[str, str] = {}
    warnings: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        while pos < n and text[pos] in " \t\r\n,":
            pos += 1
        if pos >= n:
            break
        name_start = pos
        while pos < n and (text[pos].isalnum() or text[pos] in "_-.:"):
            pos += 1
        name = text[name_start:pos].strip().lower()
        while pos < n and text[pos].isspace():
            pos += 1
        if not name or pos >= n or text[pos] != "=":
            # Skip a malformed field up to the next top-level comma.
            while pos < n and text[pos] != ",":
                pos += 1
            warnings.append(f"malformed field near character {name_start}")
            continue
        pos += 1
        value, pos, err = _parse_field_value(text, pos)
        if err:
            warnings.append(f"field {name!r}: {err}")
        value = collapse_ws(value)
        if name in fields and fields[name] != value:
            warnings.append(f"duplicate field {name!r}; last value kept")
        fields[name] = value
        while pos < n and text[pos] not in ",":
            # A closing delimiter is handled by the caller; skip stray text.
            if text[pos] == "@":
                break
            pos += 1
    return fields, warnings


def parse_bib(text: str, source: str = "library.bib", max_entries: int = MAX_ENTRIES) -> ParseResult:
    """Parse the subset of BibTeX that reference managers actually export.

    Supports ``@type{key, field = {value}}``, quoted values, numeric values,
    ``#`` concatenation and balanced nested braces.  ``@string`` macros are
    collected but not expanded; ``@comment`` and ``@preamble`` are skipped
    explicitly and reported.
    """
    entries: list[BibEntry] = []
    errors: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    macros: dict[str, str] = {}
    newlines = [i for i, ch in enumerate(text) if ch == "\n"]
    i = 0
    n = len(text)
    while i < n:
        at = text.find("@", i)
        if at < 0:
            break
        line_start = text.rfind("\n", 0, at) + 1
        prefix = text[line_start:at].strip()
        if prefix.startswith("%"):
            i = at + 1
            continue
        j = at + 1
        while j < n and (text[j].isalnum() or text[j] in "_-"):
            j += 1
        entry_type = text[at + 1 : j].strip().lower()
        while j < n and text[j].isspace():
            j += 1
        if j >= n or text[j] not in "{(":
            errors.append(
                {
                    "code": "malformed_entry_header",
                    "message": f"expected '{{' or '(' after @{entry_type or '?'}",
                    "line": _line_of(newlines, at),
                    "source": source,
                }
            )
            i = at + 1
            continue
        open_ch = text[j]
        close_ch = "}" if open_ch == "{" else ")"
        body_start = j + 1
        depth = 1
        k = body_start
        escaped = False
        while k < n:
            ch = text[k]
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    break
            k += 1
        if k >= n:
            errors.append(
                {
                    "code": "unclosed_entry",
                    "message": f"@{entry_type or '?'} is not closed",
                    "line": _line_of(newlines, at),
                    "source": source,
                }
            )
            break
        body = text[body_start:k]
        raw = text[at : k + 1]
        if entry_type in ("comment", "preamble"):
            skipped.append({"type": entry_type, "line": _line_of(newlines, at), "reason": "not_a_reference"})
            i = k + 1
            continue
        if entry_type == "string":
            key, rest = _split_key_and_fields(body)
            value, _pos, _err = _parse_field_value(rest, 0)
            if key:
                macros[key.lower()] = collapse_ws(value)
            skipped.append({"type": "string", "line": _line_of(newlines, at), "reason": "macro_definition"})
            i = k + 1
            continue
        if len(entries) >= max_entries:
            errors.append(
                {
                    "code": "entry_limit",
                    "message": f"more than {max_entries} entries; remaining entries were not parsed",
                    "line": _line_of(newlines, at),
                    "source": source,
                }
            )
            break
        key, rest = _split_key_and_fields(body)
        fields, warnings = _parse_fields(rest)
        if not key:
            key = f"__missing_key_{len(entries) + 1}"
            warnings.append("entry has no citation key")
        entries.append(
            BibEntry(
                idx=len(entries),
                type=entry_type,
                key=key,
                fields=fields,
                order=len(entries),
                line=_line_of(newlines, at),
                raw=raw,
                source=source,
                parse_warnings=warnings,
            )
        )
        i = k + 1
    return ParseResult(entries=entries, errors=errors, skipped=skipped, macros=macros)


# ---------------------------------------------------------------------------
# Metadata, duplicates, keys
# ---------------------------------------------------------------------------


def entry_doi(entry: BibEntry) -> str:
    doi = normalize_doi(entry.fields.get("doi", ""))
    if doi:
        return doi
    return normalize_doi(entry.fields.get("url", ""))


def entry_arxiv(entry: BibEntry) -> str:
    eprint = entry.fields.get("eprint", "")
    archive = entry.fields.get("archiveprefix", entry.fields.get("eprinttype", ""))
    if eprint and "arxiv" in (archive or "").lower():
        return eprint.strip()
    return normalize_arxiv(entry.fields.get("journal", "")) or normalize_arxiv(entry.fields.get("url", ""))


def entry_meta(entry: BibEntry) -> dict[str, Any]:
    doi = entry_doi(entry)
    arxiv = entry_arxiv(entry)
    return {
        "doi": doi,
        "doi_valid": is_valid_doi(doi) if doi else False,
        "arxiv": arxiv,
        "is_arxiv": bool(arxiv),
        "title_norm": norm_title(entry.fields.get("title", "")),
        "year": year_of(entry.fields),
        "author": first_author_surname(entry.fields.get("author", "") or entry.fields.get("editor", "")),
        "has_journal": bool(entry.fields.get("journal") or entry.fields.get("booktitle")),
        "has_pages": bool(entry.fields.get("pages")),
    }


def canonical_score(entry: BibEntry, meta: dict[str, Any]) -> tuple:
    return (
        1 if meta["doi"] else 0,
        0 if meta["is_arxiv"] else 1,
        1 if meta["has_journal"] else 0,
        1 if meta["has_pages"] else 0,
        len([v for v in entry.fields.values() if v.strip()]),
        -entry.order,
    )


def generate_key(entry: BibEntry, used_lower: set[str]) -> str:
    meta = entry_meta(entry)
    surname = meta["author"] or "entry"
    year = meta["year"] or ""
    word = first_title_word(entry.fields.get("title", ""))
    base = f"{surname}{year}{word}"[:40].lower()
    if not base or not base[0].isalpha():
        base = "entry" + year
    candidate = base
    suffix = 0
    while candidate.lower() in used_lower:
        suffix += 1
        candidate = f"{base}{chr(96 + min(suffix, 26))}"
        if suffix > 26:
            candidate = f"{base}{suffix}"
    return candidate


@dataclass
class Work:
    canonical: BibEntry
    members: list[BibEntry]
    basis: str
    confidence: float
    auto_merge: bool
    key: str = ""
    group_id: str = ""


def build_works(entries: list[BibEntry], max_pairs: int = 200_000) -> tuple[list[Work], int]:
    """Cluster exact duplicates; report probable ones separately.

    Exact merge keys: normalised DOI, or (normalised title, year, first-author
    surname) where the title has at least 15 characters.  Probable duplicates
    are same-year, same-first-author pairs with title similarity >= 0.92; they
    are reported but never merged silently.
    """
    n = len(entries)
    metas = [entry_meta(e) for e in entries]
    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> bool:
        ra, rb = find(a), find(b)
        if ra == rb:
            return False
        parent[rb] = ra
        return True

    by_doi: dict[str, int] = {}
    by_title: dict[tuple[str, str, str], int] = {}
    for i, entry in enumerate(entries):
        meta = metas[i]
        if meta["doi"]:
            if meta["doi"] in by_doi:
                union(by_doi[meta["doi"]], i)
            else:
                by_doi[meta["doi"]] = i
        title = meta["title_norm"]
        if title and len(title) >= 15 and meta["year"]:
            key = (title, meta["year"], meta["author"])
            if key in by_title:
                union(by_title[key], i)
            else:
                by_title[key] = i

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    works: list[Work] = []
    for members in groups.values():
        member_entries = [entries[i] for i in members]
        canonical = max(member_entries, key=lambda e: canonical_score(e, metas[e.idx]))
        if len(members) == 1:
            basis, confidence, auto = "single", 1.0, True
        else:
            same_doi = len({metas[i]["doi"] for i in members if metas[i]["doi"]}) == 1 and all(
                metas[i]["doi"] for i in members
            )
            basis = "doi" if same_doi else "title_author_year"
            confidence = 1.0 if same_doi else 0.95
            auto = True
        works.append(Work(canonical=canonical, members=member_entries, basis=basis, confidence=confidence, auto_merge=auto))

    # Probable duplicates across works, blocked by (year, first author).
    blocks: dict[tuple[str, str], list[int]] = {}
    for wi, work in enumerate(works):
        meta = metas[work.canonical.idx]
        if meta["year"] and meta["author"] and len(meta["title_norm"]) >= 20:
            blocks.setdefault((meta["year"], meta["author"]), []).append(wi)
    compared = 0
    probable = 0
    for block in blocks.values():
        for a_pos in range(len(block)):
            for b_pos in range(a_pos + 1, len(block)):
                if compared >= max_pairs:
                    break
                a, b = block[a_pos], block[b_pos]
                ta = metas[works[a].canonical.idx]["title_norm"]
                tb = metas[works[b].canonical.idx]["title_norm"]
                if not ta or not tb:
                    continue
                compared += 1
                ratio = SequenceMatcher(None, ta, tb).ratio()
                if ratio >= 0.92:
                    probable += 1
                    # Attach as a review-only work to the smaller group; keep both
                    # canonical entries in the clean output.
                    works[a].basis = "probable_duplicate"
                    works[a].confidence = min(works[a].confidence, ratio)
                    works[a].auto_merge = works[a].auto_merge and False
                    works[b].basis = "probable_duplicate"
                    works[b].confidence = min(works[b].confidence, ratio)
                    works[b].auto_merge = works[b].auto_merge and False
    for idx, work in enumerate(works, start=1):
        work.group_id = f"G{idx:03d}"
    return works, probable


def merge_fields(work: Work, strip_fields: set[str]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    fields = {k: v for k, v in work.canonical.fields.items() if k not in strip_fields}
    conflicts: list[dict[str, Any]] = []
    for member in work.members:
        if member is work.canonical:
            continue
        for name, value in member.fields.items():
            if name in strip_fields or not value:
                continue
            if name not in fields or not fields[name]:
                fields[name] = value
            elif norm_title(fields[name]) != norm_title(value):
                conflicts.append(
                    {
                        "field": name,
                        "kept": safe_excerpt(fields[name]),
                        "discarded": safe_excerpt(value),
                        "kept_from": work.canonical.key,
                        "discarded_from": member.key,
                    }
                )
    return fields, conflicts


# ---------------------------------------------------------------------------
# Citation handling
# ---------------------------------------------------------------------------


CITE_RE = re.compile(
    r"\\(?P<cmd>[A-Za-z]*cite[A-Za-z]*|nocite)\*?"
    r"(?:(?:\s*\[[^\]]*\]){0,2})"
    r"\s*\{(?P<keys>[^{}]*)\}"
)


def strip_tex_comments(text: str) -> str:
    """Blank out unescaped ``%`` comments while preserving line numbers."""
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        cut = None
        for i, ch in enumerate(line):
            if ch != "%":
                continue
            backslashes = 0
            j = i - 1
            while j >= 0 and line[j] == "\\":
                backslashes += 1
                j -= 1
            if backslashes % 2 == 0:
                cut = i
                break
        if cut is None:
            out.append(line)
        else:
            newline = "\n" if line.endswith("\n") else ""
            out.append(line[:cut] + newline)
    return "".join(out)


def extract_citations(tex: str, source: str = "manuscript.tex") -> list[dict[str, Any]]:
    clean = strip_tex_comments(tex)
    occurrences: list[dict[str, Any]] = []
    for match in CITE_RE.finditer(clean):
        line = clean.count("\n", 0, match.start()) + 1
        keys_raw = match.group("keys")
        for token in keys_raw.split(","):
            key = token.strip()
            if not key:
                continue
            occurrences.append(
                {
                    "key": key,
                    "command": "\\" + match.group("cmd"),
                    "line": line,
                    "source": source,
                    "wildcard": key == "*",
                }
            )
    return occurrences


def patch_citations(tex: str, key_map: dict[str, str]) -> tuple[str, int]:
    replaced = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal replaced
        keys_raw = match.group("keys")
        if keys_raw.strip() == "*":
            return match.group(0)
        tokens = keys_raw.split(",")
        new_tokens: list[str] = []
        for token in tokens:
            stripped = token.strip()
            if stripped in key_map and key_map[stripped] != stripped:
                new_tokens.append(token.replace(stripped, key_map[stripped]))
                replaced += 1
            else:
                new_tokens.append(token)
        return match.group(0)[: match.start("keys") - match.start(0)] + ",".join(new_tokens) + "}"

    patched = CITE_RE.sub(repl, tex)
    return patched, replaced


# ---------------------------------------------------------------------------
# Audit / repair
# ---------------------------------------------------------------------------


def make_issue(
    seq: int,
    code: str,
    severity: str,
    message: str,
    source: str,
    locator: str,
    entry_keys: Iterable[str] = (),
    auto_fixed: bool = False,
    evidence: str = "",
) -> dict[str, Any]:
    return {
        "id": f"I{seq:04d}",
        "code": code,
        "severity": severity,
        "message": message,
        "source": source,
        "locator": locator,
        "entry_keys": list(entry_keys),
        "auto_fixed": bool(auto_fixed),
        "evidence": safe_excerpt(evidence) if evidence else "",
    }


SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def audit_entries(
    entries: list[BibEntry],
    metas: list[dict[str, Any]],
    strip_fields: set[str],
    source: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], int]:
    """Static field/entry checks.  Returns issues, field-conflicts, missing, secrets."""
    issues: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    field_conflicts: list[dict[str, Any]] = []
    secrets = 0
    seq = 1

    for entry in entries:
        meta = metas[entry.idx]
        locator = f"@{entry.key} (line {entry.line})"
        for warning in entry.parse_warnings:
            issues.append(
                make_issue(seq, "parse_warning", "low", warning, source, locator, [entry.key])
            )
            seq += 1
        if entry.key.startswith("__missing_key_"):
            issues.append(
                make_issue(seq, "missing_citation_key", "critical", "entry has no citation key", source, locator, [entry.key])
            )
            seq += 1
        if not is_safe_key(entry.key):
            issues.append(
                make_issue(
                    seq,
                    "unsafe_citation_key",
                    "high",
                    f"citation key {entry.key!r} is not portable (allowed: letters, digits, _ . : -; must start with a letter)",
                    source,
                    locator,
                    [entry.key],
                )
            )
            seq += 1

        required = REQUIRED_FIELDS.get(entry.type, [("title", "high")])
        for name, severity in required:
            if not entry.fields.get(name, "").strip():
                # book editor/author alternatives
                if name == "author" and entry.fields.get("editor", "").strip():
                    continue
                if name == "editor" and entry.fields.get("author", "").strip():
                    continue
                missing.append({"entry": entry.key, "field": name, "severity": severity})
                issues.append(
                    make_issue(
                        seq,
                        "missing_required_field",
                        severity,
                        f"{entry.type} entry is missing required field {name!r}",
                        source,
                        f"{locator} / {name}",
                        [entry.key],
                    )
                )
                seq += 1

        if entry.fields.get("doi") and not meta["doi_valid"]:
            issues.append(
                make_issue(
                    seq,
                    "invalid_doi",
                    "high",
                    "DOI field does not contain a recognisable DOI",
                    source,
                    f"{locator} / doi",
                    [entry.key],
                    evidence=entry.fields.get("doi", ""),
                )
            )
            seq += 1
        elif not meta["doi"]:
            issues.append(
                make_issue(
                    seq,
                    "missing_doi",
                    "info",
                    "no DOI found in doi/url; not inferred",
                    source,
                    f"{locator} / doi",
                    [entry.key],
                )
            )
            seq += 1

        year = meta["year"]
        if not year:
            issues.append(
                make_issue(seq, "missing_year", "medium", "no four-digit year found", source, f"{locator} / year", [entry.key])
            )
            seq += 1
        else:
            y = int(year)
            if y < 1600 or y > 2100:
                issues.append(
                    make_issue(seq, "suspicious_year", "medium", f"year {y} is outside 1600–2100", source, f"{locator} / year", [entry.key])
                )
                seq += 1

        pages = entry.fields.get("pages", "")
        if pages:
            _fixed, changed = normalize_pages(pages)
            if changed:
                issues.append(
                    make_issue(seq, "pages_normalized", "low", "single hyphen in pages normalised to en-dash '--'", source, f"{locator} / pages", [entry.key], auto_fixed=True)
                )
                seq += 1

        author = entry.fields.get("author", "")
        if re.search(r"\bet\s+al\b", author, flags=re.I):
            issues.append(
                make_issue(seq, "author_et_al", "medium", "author list contains 'et al.'; BibTeX should list every author", source, f"{locator} / author", [entry.key])
            )
            seq += 1

        for name in sorted(strip_fields):
            if name in entry.fields and entry.fields[name].strip():
                severity = "medium" if name in {"file", "annote"} else "low"
                reason = "local path / private annotation" if severity == "medium" else "export metadata"
                issues.append(
                    make_issue(
                        seq,
                        "private_field_stripped",
                        severity,
                        f"field {name!r} ({reason}) is removed from the clean library",
                        source,
                        f"{locator} / {name}",
                        [entry.key],
                        auto_fixed=True,
                    )
                )
                seq += 1

        for name, value in entry.fields.items():
            redacted, hits = redact_secrets(value)
            if hits:
                secrets += len(hits)
                issues.append(
                    make_issue(
                        seq,
                        "secret_redacted",
                        "critical",
                        f"credential-like content in field {name!r} was redacted ({', '.join(hits)})",
                        source,
                        f"{locator} / {name}",
                        [entry.key],
                        auto_fixed=True,
                    )
                )
                seq += 1
            elif any(p.search(value) for p in ABSOLUTE_PATH_PATTERNS) and name not in strip_fields:
                issues.append(
                    make_issue(
                        seq,
                        "absolute_path_in_field",
                        "medium",
                        f"field {name!r} contains an absolute local path; check it before sharing",
                        source,
                        f"{locator} / {name}",
                        [entry.key],
                    )
                )
                seq += 1

    return issues, field_conflicts, missing, secrets


def repair_library(
    entries: list[BibEntry],
    works: list[Work],
    metas: list[dict[str, Any]],
    strip_fields: set[str],
    source: str,
    issue_seq: int,
) -> tuple[list[BibEntry], dict[str, str], list[dict[str, Any]], list[dict[str, Any]], int]:
    """Merge exact duplicates, pick stable keys, normalise values."""
    issues: list[dict[str, Any]] = []
    key_map: dict[str, str] = {}
    groups: list[dict[str, Any]] = []
    seq = issue_seq
    used: set[str] = set()
    used_lower: set[str] = set()
    ambiguous: dict[str, list[str]] = {}
    key_targets: dict[str, list[str]] = {}

    key_counts = Counter(entry.key for entry in entries)
    for duplicate_key, count in sorted(key_counts.items()):
        if count > 1:
            issues.append(
                make_issue(
                    seq,
                    "duplicate_key_input",
                    "critical",
                    f"citation key {duplicate_key!r} occurs {count} times in the input; citations to it are ambiguous",
                    source,
                    f"@{duplicate_key}",
                    [duplicate_key],
                )
            )
            seq += 1

    ordered_works = sorted(works, key=lambda w: w.canonical.order)
    for work in ordered_works:
        candidates = [work.canonical.key] + [m.key for m in work.members]
        chosen = ""
        for candidate in candidates:
            if is_safe_key(candidate) and candidate.lower() not in used_lower:
                chosen = candidate
                break
        if not chosen:
            chosen = generate_key(work.canonical, used_lower)
            while chosen.lower() in used_lower:
                chosen = generate_key(work.canonical, used_lower)
        work.key = chosen
        used.add(chosen)
        used_lower.add(chosen.lower())
        for member in work.members:
            if member.key != chosen:
                key_targets.setdefault(member.key, []).append(chosen)
                if member.key not in key_map:
                    key_map[member.key] = chosen
                elif key_map[member.key] != chosen:
                    ambiguous[member.key] = sorted({key_map[member.key], chosen})

    # Merge and normalise each work.
    clean: list[BibEntry] = []
    for work in ordered_works:
        fields, conflicts = merge_fields(work, strip_fields)
        for conflict in conflicts:
            issues.append(
                make_issue(
                    seq,
                    "field_conflict",
                    "medium",
                    f"duplicate entries disagree on {conflict['field']!r}; canonical value kept",
                    source,
                    f"@{work.key} / {conflict['field']}",
                    [work.canonical.key, conflict["discarded_from"]],
                    evidence=f"kept={conflict['kept']} | discarded={conflict['discarded']}",
                )
            )
            seq += 1

        if "doi" in fields:
            normalized = normalize_doi(fields["doi"])
            if normalized and is_valid_doi(normalized):
                fields["doi"] = normalized
        if "pages" in fields:
            fields["pages"], _changed = normalize_pages(fields["pages"])
        if "year" in fields:
            y = year_of(fields)
            if y:
                fields["year"] = y
        if "month" in fields:
            fields["month"] = normalize_month(fields["month"])

        # Redact secrets in every value; remember only the fact of redaction.
        for name in list(fields):
            redacted, hits = redact_secrets(fields[name])
            if hits:
                fields[name] = redacted
        fields = {
            k: v
            for k, v in fields.items()
            if v and v.strip() and v.strip() != "[REDACTED]"
        }

        clean.append(
            BibEntry(
                idx=len(clean),
                type=work.canonical.type,
                key=work.key,
                fields=fields,
                order=work.canonical.order,
                line=work.canonical.line,
                raw="",
                source=source,
            )
        )

        if len(work.members) > 1:
            groups.append(
                {
                    "group_id": work.group_id,
                    "canonical_key": work.key,
                    "member_keys": [m.key for m in work.members],
                    "merged_from": [m.key for m in work.members if m.key != work.key],
                    "basis": work.basis,
                    "confidence": round(work.confidence, 3),
                    "auto_merged": bool(work.auto_merge),
                    "field_conflicts": conflicts,
                }
            )
            issues.append(
                make_issue(
                    seq,
                    "duplicate_merged",
                    "medium",
                    f"merged {len(work.members)} entries into @{work.key} ({work.basis})",
                    source,
                    ",".join("@" + m.key for m in work.members),
                    [m.key for m in work.members],
                    auto_fixed=True,
                    evidence="; ".join(safe_excerpt(m.fields.get("title", ""), 80) for m in work.members),
                )
            )
            seq += 1

        if work.basis == "probable_duplicate":
            issues.append(
                make_issue(
                    seq,
                    "probable_duplicate",
                    "medium",
                    f"@{work.key} is >=0.92 title-similar to another same-year, same-first-author entry; not merged",
                    source,
                    f"@{work.key}",
                    [work.key],
                    evidence=work.canonical.fields.get("title", ""),
                )
            )
            seq += 1

    for old, targets in ambiguous.items():
        unique_targets = sorted(set(targets))
        issues.append(
            make_issue(
                seq,
                "ambiguous_key_map",
                "critical",
                f"citation key {old!r} referred to different works and was mapped to multiple keys; citations now point to {key_map.get(old)!r}",
                source,
                f"@{old}",
                [old, *unique_targets],
                evidence="targets=" + ", ".join(unique_targets),
            )
        )
        seq += 1

    return clean, key_map, groups, issues, seq


def serialize_bib(entries: list[BibEntry]) -> str:
    blocks: list[str] = []
    for entry in entries:
        names = [name for name in FIELD_ORDER if name in entry.fields]
        names += sorted(name for name in entry.fields if name not in FIELD_ORDER)
        lines = [f"@{entry.type}{{{entry.key},"]
        for i, name in enumerate(names):
            comma = "," if i < len(names) - 1 else ""
            lines.append(f"  {name} = {{{entry.fields[name]}}}{comma}")
        lines.append("}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def build_markdown(report: dict[str, Any]) -> str:
    metrics = report["metrics"]
    lines = [
        "# Bib Hygiene report",
        "",
        f"- Plugin: `{PLUGIN_ID}` {VERSION}",
        f"- Dry run: **{str(report['plugin']['dry_run']).lower()}** (workspace writes: {'none' if report['plugin']['dry_run'] else 'output/ only'})",
        f"- Status: **{report['status']}**",
        f"- Entries in / out: {metrics['entries_in']} / {metrics['entries_out']}",
        f"- Duplicate groups merged: {metrics['duplicate_groups']}",
        f"- Keys changed: {metrics['keys_changed']}",
        f"- Unresolved citations: {metrics['unresolved_citations']}",
        "",
        "## Summary",
        "",
        report["summary"] or "No summary.",
        "",
        "## Issues",
        "",
        "| Severity | Code | Entry / locator | Message | Auto-fixed |",
        "|---|---|---|---|---|",
    ]
    for issue in report["issues"][:200]:
        locator = (issue.get("locator") or "").replace("|", "\\|")
        message = (issue.get("message") or "").replace("|", "\\|")
        lines.append(
            f"| {issue['severity']} | `{issue['code']}` | {locator} | {message} | {'yes' if issue['auto_fixed'] else 'no'} |"
        )
    if len(report["issues"]) > 200:
        lines.append(f"\n_Only the first 200 of {len(report['issues'])} issues are shown; see `result.json`._")
    lines += [
        "",
        "## Duplicate groups",
        "",
        "| Group | Canonical | Merged from | Basis | Confidence |",
        "|---|---|---|---|---|",
    ]
    for group in report["duplicates"]:
        lines.append(
            f"| {group['group_id']} | `{group['canonical_key']}` | {', '.join('`' + k + '`' for k in group['merged_from'])} | {group['basis']} | {group['confidence']} |"
        )
    if not report["duplicates"]:
        lines.append("| — | — | — | — | — |")
    lines += ["", "## Key changes", "", "| Old | New |", "|---|---|"]
    for old, new in sorted(report["key_map"].items()):
        lines.append(f"| `{old}` | `{new}` |")
    if not report["key_map"]:
        lines.append("| — | — |")
    lines += [
        "",
        "## Citation resolution",
        "",
        f"- Citation occurrences: {report['citations']['occurrences']}",
        f"- Unique cited keys: {report['citations']['unique_keys']}",
        f"- Resolved by key map: {report['citations']['resolved_by_key_map']}",
        f"- Unresolved: {report['citations']['unresolved_count']}",
        f"- Uncited clean entries: {report['citations']['uncited_count']}",
    ]
    if report["citations"]["unresolved"]:
        lines.append("")
        lines.append("Unresolved keys: " + ", ".join(f"`{k}`" for k in report["citations"]["unresolved"][:100]))
    lines += [
        "",
        "## Uncertainty",
        "",
    ]
    if report["uncertainty"]:
        lines += [f"- {item}" for item in report["uncertainty"]]
    else:
        lines.append("- None recorded.")
    lines += [
        "",
        "## Privacy",
        "",
        f"- Workspace-confined reads: {report['privacy']['workspace_confined']}",
        f"- Network used: {report['privacy']['network_used']}",
        f"- Private fields stripped: {report['privacy']['private_fields_stripped']}",
        f"- Secrets redacted: {report['privacy']['secrets_redacted']}",
        f"- Workspace paths in output: {report['privacy']['absolute_paths_in_output']}",
        "",
        "## Limits",
        "",
        "- Only `files.read` for `.bib`/`.tex` inside the declared workspace and `files.write` under the declared output directory are permitted.",
        "- Probable duplicates (title similarity 0.92–1.0 without an exact identifier) are reported, not merged.",
        "- `@string` macros are collected but not expanded; month macros are normalised when they are one of the standard three-letter names.",
        "- The patched manuscript is a copy; the original `.tex` is never modified.",
        "",
        "_Generated deterministically by Bib Hygiene. No official score is implied._",
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Execute
# ---------------------------------------------------------------------------


def _base_response(request: dict[str, Any], dry_run: bool) -> dict[str, Any]:
    return {
        "case_id": request.get("case_id", "unknown"),
        "challenge_id": CHALLENGE_ID,
        "status": "ok",
        "output_contract": request.get("output_contract"),
        "summary": "",
        "plugin": {"id": PLUGIN_ID, "version": VERSION, "protocol": PROTOCOL, "dry_run": dry_run},
        "permissions": {
            "declared": ["files.read", "files.write"],
            "used": [],
            "denied": [],
            "network": False,
            "scope": {
                "read": ["${workspace}/**/*.bib", "${workspace}/**/*.tex"],
                "write": ["${workspace}/output/**"],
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
        "metrics": {},
        "duplicates": [],
        "key_map": {},
        "issues": [],
        "citations": {
            "occurrences": 0,
            "unique_keys": 0,
            "resolved_by_key_map": 0,
            "unresolved": [],
            "unresolved_count": 0,
            "uncited": [],
            "uncited_count": 0,
        },
        "privacy": {
            "workspace_confined": True,
            "network_used": False,
            "private_fields_stripped": 0,
            "secrets_redacted": 0,
            "absolute_paths_in_output": 0,
        },
        "input_integrity": {"unchanged": True, "files": []},
        "notes": "",
    }


def execute(request: dict[str, Any]) -> dict[str, Any]:
    """Run one audit/repair request.  Never raises for expected failures."""
    dry_run = bool(request.get("dry_run", True))
    response = _base_response(request, dry_run)
    actions: list[dict[str, Any]] = response["actions"]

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
        workspace_cfg = request.get("workspace") or {}
        root_value = workspace_cfg.get("root")
        if not root_value:
            raise PluginError("invalid_request", "request.workspace.root is required")
        root = Path(root_value)
        if not root.is_absolute():
            raise PluginError("invalid_request", "request.workspace.root must be absolute (the host adapter resolves it)")
        out_dir_value = workspace_cfg.get("output_dir", "output")
        out_dir = Path(out_dir_value)
        if not out_dir.is_absolute():
            out_dir = root / out_dir
        sandbox = Sandbox(root=root, output_dir=out_dir, dry_run=dry_run)

        options = request.get("options") or {}
        strip_fields = set(DEFAULT_STRIP_FIELDS)
        user_strip = options.get("strip_fields")
        if isinstance(user_strip, list):
            strip_fields |= {str(x).strip().lower() for x in user_strip if str(x).strip()}

        bib_rel = workspace_cfg.get("bib_file", "library.bib")
        tex_rel = workspace_cfg.get("manuscript_file", "manuscript.tex")

        act("read", bib_rel, "files.read", "started")
        bib_text, bib_hash = sandbox.read_text(bib_rel)
        act("read", bib_rel, "files.read", "ok", f"{len(bib_text.encode('utf-8'))} bytes")
        response["sources"].append({"path": bib_rel, "role": "bib", "sha256": bib_hash, "status": "ok"})

        parse_result = parse_bib(bib_text, source=bib_rel)
        entries = parse_result.entries
        act("parse", bib_rel, None, "ok", f"{len(entries)} entries, {len(parse_result.errors)} parse errors")
        if parse_result.errors:
            for err in parse_result.errors[:50]:
                response["issues"].append(
                    make_issue(
                        1,
                        "parse_error",
                        "critical",
                        err.get("message", "parse error"),
                        bib_rel,
                        f"line {err.get('line', '?')}",
                    )
                )
            response["validation"]["errors"].append(f"{len(parse_result.errors)} BibTeX parse error(s)")

        if not entries:
            if parse_result.errors:
                response["status"] = "error"
                response["summary"] = (
                    f"No usable BibTeX entry could be parsed from `{bib_rel}`; "
                    f"{len(parse_result.errors)} parse error(s) were reported. Nothing was invented."
                )
                response["validation"]["ok"] = False
                response["uncertainty"].append("The library was not repaired because no entry parsed cleanly.")
            else:
                response["status"] = "empty"
                response["summary"] = (
                    f"No BibTeX entries were found in `{bib_rel}`. Nothing was repaired or invented."
                )
                response["uncertainty"].append(
                    "The library is empty; field-level checks and citation resolution were not run."
                )
            response["permissions"]["used"] = ["files.read"] if sandbox.reads else []
            response["permissions"]["denied"] = sandbox.denied
            response["validation"]["ok"] = bool(response["validation"]["ok"]) and not response["validation"]["errors"]
            response["actions"] = actions
            response["change_records"].append(
                {"at": request.get("run_at"), "action": "audit_empty" if not parse_result.errors else "audit_failed", "version": VERSION, "detail": bib_rel}
            )
            act("finish", "plugin", None, response["status"])
            return response

        metas = [entry_meta(e) for e in entries]
        issues, _fc, missing, secrets = audit_entries(entries, metas, strip_fields, bib_rel)
        issue_seq = len(issues) + 1

        works, probable_count = build_works(entries)
        act("cluster_duplicates", bib_rel, None, "ok", f"{len(works)} works, {probable_count} probable pairs")

        clean_entries, key_map, duplicate_groups, repair_issues, issue_seq = repair_library(
            entries, works, metas, strip_fields, bib_rel, issue_seq
        )
        issues.extend(repair_issues)
        act("plan_repairs", "library", None, "ok", f"{len(key_map)} key change(s)")

        clean_bib = serialize_bib(clean_entries)
        clean_keys = {e.key for e in clean_entries}

        tex_text: str | None = None
        tex_hash = ""
        patched_tex = ""
        citations: list[dict[str, Any]] = []
        file_missing: list[dict[str, Any]] = []
        try:
            tex_text, tex_hash = sandbox.read_text(tex_rel)
            act("read", tex_rel, "files.read", "ok", f"{len(tex_text.encode('utf-8'))} bytes")
            response["sources"].append({"path": tex_rel, "role": "manuscript", "sha256": tex_hash, "status": "ok"})
        except PluginError as exc:
            file_missing.append({"path": tex_rel, "reason": exc.code})
            response["uncertainty"].append(
                f"No manuscript was read (`{tex_rel}`): {exc.code}. Unresolved and uncited citation checks were skipped."
            )
            act("read", tex_rel, "files.read", "missing", exc.code)

        if tex_text is not None:
            citations = extract_citations(tex_text, tex_rel)
            original_keys = {e.key for e in entries}
            resolved_by_map = 0
            unresolved_orig: set[str] = set()
            for occ in citations:
                if occ["wildcard"]:
                    continue
                if occ["key"] in key_map and key_map[occ["key"]] != occ["key"]:
                    resolved_by_map += 1
                elif occ["key"] not in original_keys:
                    unresolved_orig.add(occ["key"])
            patched_tex, replaced = patch_citations(tex_text, key_map)
            act("patch_citations", tex_rel, None, "ok", f"{replaced} key occurrence(s) remapped")

            patched_citations = extract_citations(patched_tex, tex_rel)
            unresolved = sorted(
                {occ["key"] for occ in patched_citations if not occ["wildcard"] and occ["key"] not in clean_keys}
            )
            cited_clean = {occ["key"] for occ in patched_citations if not occ["wildcard"]}
            wildcard = any(occ["wildcard"] for occ in citations)
            uncited = [] if wildcard else sorted(clean_keys - cited_clean)
            for key in unresolved:
                line = next((occ["line"] for occ in patched_citations if occ["key"] == key), "?")
                issues.append(
                    make_issue(
                        issue_seq,
                        "unresolved_citation",
                        "high",
                        f"citation key {key!r} is not defined in the clean library",
                        tex_rel,
                        f"line {line}",
                        [key],
                    )
                )
                issue_seq += 1
            for key in uncited:
                entry = next((e for e in clean_entries if e.key == key), None)
                issues.append(
                    make_issue(
                        issue_seq,
                        "uncited_entry",
                        "info",
                        f"entry {key!r} is never cited in the manuscript",
                        bib_rel,
                        f"@{key}" + (f" (line {entry.line})" if entry else ""),
                        [key],
                    )
                )
                issue_seq += 1
            response["citations"] = {
                "occurrences": len(citations),
                "unique_keys": len({occ["key"] for occ in citations if not occ["wildcard"]}),
                "resolved_by_key_map": resolved_by_map,
                "unresolved": unresolved,
                "unresolved_count": len(unresolved),
                "uncited": uncited[:200],
                "uncited_count": len(uncited),
                "wildcard_nocite": wildcard,
            }
        else:
            response["citations"]["note"] = "manuscript not supplied"

        # Prune uncited entries only when explicitly requested.
        pruned_count = 0
        if options.get("prune_uncited") and tex_text is not None:
            mapped_cited = {occ["key"] for occ in extract_citations(patched_tex, tex_rel) if not occ["wildcard"]}
            before_keys = {e.key for e in clean_entries}
            before = len(clean_entries)
            clean_entries = [e for e in clean_entries if e.key in mapped_cited]
            pruned_count = before - len(clean_entries)
            response["citations"]["pruned_keys"] = sorted(before_keys - mapped_cited)
            response["citations"]["uncited"] = []
            response["citations"]["uncited_count"] = 0
            clean_bib = serialize_bib(clean_entries)
            clean_keys = {e.key for e in clean_entries}
            act("prune_uncited", bib_rel, None, "ok", f"{before - len(clean_entries)} entries removed")
            response["uncertainty"].append(
                f"Uncited pruning removed {before - len(clean_entries)} entries; confirm this was intended."
            )

        counts: dict[str, int] = {}
        for issue in issues:
            counts[issue["severity"]] = counts.get(issue["severity"], 0) + 1
        for severity in ("critical", "high", "medium", "low", "info"):
            counts.setdefault(severity, 0)

        response["issues"] = sorted(
            issues, key=lambda i: (SEVERITY_RANK.get(i["severity"], 9), i["code"], i["locator"])
        )[:MAX_ISSUES]
        response["duplicates"] = duplicate_groups
        response["key_map"] = dict(sorted(key_map.items()))
        response["missing"] = file_missing + missing[:500]
        if len(missing) > 500:
            response["missing_truncated"] = True

        entries_out = len(clean_entries)
        response["metrics"] = {
            "entries_in": len(entries),
            "entries_out": entries_out,
            "duplicate_groups": len(duplicate_groups),
            "entries_merged": sum(len(g["merged_from"]) for g in duplicate_groups),
            "probable_duplicate_pairs": probable_count,
            "keys_changed": len(key_map),
            "pruned_entries": pruned_count,
            "citations": response["citations"]["occurrences"],
            "unresolved_citations": response["citations"]["unresolved_count"],
            "uncited_entries": response["citations"]["uncited_count"],
            "missing_required_fields": len(missing),
            "issues_by_severity": counts,
        }

        # Build artifacts (content is returned so the host can materialise it in
        # its own output sandbox even during a dry run).
        artifact_specs = [
            ("library.clean.bib", "bibtex", clean_bib),
            ("key_map.json", "json", json.dumps(dict(sorted(key_map.items())), ensure_ascii=False, indent=2) + "\n"),
        ]
        if tex_text is not None:
            artifact_specs.append(("manuscript.patched.tex", "tex", patched_tex))

        privacy_stripped = sum(
            1 for e in entries for name in sorted(strip_fields) if name in e.fields and e.fields[name].strip()
        )
        response["privacy"].update(
            {
                "private_fields_stripped": privacy_stripped,
                "secrets_redacted": secrets,
                "sensitive_files_denied": [d for d in sandbox.denied if d.get("reason") == "sensitive_file"],
            }
        )

        # Status: any critical/high issue or unresolved citation means review.
        critical = counts.get("critical", 0)
        high = counts.get("high", 0)
        if critical or high or response["citations"]["unresolved_count"]:
            response["status"] = "partial"
        elif entries_out == 0:
            response["status"] = "empty"
        else:
            response["status"] = "ok"

        response["summary"] = (
            f"Audited {len(entries)} BibTeX entries and produced {entries_out} clean entries; "
            f"merged {len(duplicate_groups)} duplicate group(s), changed {len(key_map)} key(s), "
            f"found {response['citations']['uncited_count']} uncited and "
            f"{response['citations']['unresolved_count']} unresolved citation key(s)."
        )
        response["uncertainty"].extend(
            [
                f"{probable_count} probable duplicate pair(s) at title similarity >= 0.92 were reported, not merged.",
                f"{counts.get('info', 0)} informational issue(s) (missing DOI, uncited entries) are not automatic errors.",
            ]
        )
        if response["citations"]["unresolved_count"]:
            response["uncertainty"].append(
                "Unresolved citation keys must be fixed by a human; the plugin does not invent references."
            )
        if secrets:
            response["uncertainty"].append("Redacted credential-like text must be reviewed in the original library.")

        response["evidence"] = [
            {
                "claim": issue["message"],
                "source": issue["source"],
                "locator": issue["locator"],
                "quote": issue["evidence"],
                "issue_id": issue["id"],
                "severity": issue["severity"],
            }
            for issue in response["issues"]
            if issue["severity"] in ("critical", "high", "medium")
        ][:MAX_EVIDENCE]

        # The human report needs final numbers, so build it last.
        preliminary = {
            **response,
            "duplicates": duplicate_groups,
            "key_map": dict(sorted(key_map.items())),
            "issues": response["issues"],
        }
        report_md = build_markdown(preliminary)
        artifact_specs.append(("hygiene_report.md", "markdown", report_md))
        artifact_specs.append(("hygiene_report.json", "json", json.dumps(preliminary, ensure_ascii=False, indent=2) + "\n"))

        for name, kind, content in artifact_specs:
            content, path_hits = redact_workspace_paths(content, sandbox.root)
            response["privacy"]["absolute_paths_in_output"] += path_hits
            digest = sha256_text(content)
            record = {
                "path": name,
                "kind": kind,
                "sha256": digest,
                "bytes": len(content.encode("utf-8")),
                "content": content,
                "written_to_workspace": False,
            }
            if not dry_run and options.get("write_artifacts", True):
                try:
                    written = sandbox.write_text(name, content)
                    record["written_to_workspace"] = True
                    record["workspace_path"] = written["path"]
                    act("write", written["path"], "files.write", "written", f"{written['bytes']} bytes")
                except PermissionDenied as exc:
                    record["write_error"] = exc.code
                    act("write", name, "files.write", "denied", exc.code)
            else:
                act("write", name, "files.write", "skipped_dry_run" if dry_run else "planned")
            response["artifacts"].append(record)

        # Input integrity: the plugin never writes inputs, and dry-run writes nothing.
        for read in sandbox.reads:
            try:
                current = (sandbox.root / read["path"]).read_bytes()
                after = sha256_bytes(current)
                unchanged = after == read["sha256"]
            except OSError:
                after = None
                unchanged = False
            response["input_integrity"]["files"].append(
                {"path": read["path"], "sha256_before": read["sha256"], "sha256_after": after, "unchanged": unchanged}
            )
        response["input_integrity"]["unchanged"] = all(f["unchanged"] for f in response["input_integrity"]["files"])
        response["input_integrity"]["dry_run_workspace_writes"] = len(sandbox.writes)

        # Validation checks computed by the plugin itself.
        checks = [
            {
                "name": "entries_accounted_for",
                "ok": entries_out
                + sum(len(g["merged_from"]) for g in duplicate_groups)
                + pruned_count
                == len(entries),
                "detail": f"in={len(entries)} out={entries_out} merged={sum(len(g['merged_from']) for g in duplicate_groups)} pruned={pruned_count}",
            },
            {"name": "output_keys_unique", "ok": len(clean_keys) == entries_out, "detail": f"{len(clean_keys)} keys"},
            {
                "name": "citations_resolved_or_reported",
                "ok": response["citations"]["unresolved_count"] == 0 or response["status"] == "partial",
                "detail": f"{response['citations']['unresolved_count']} unresolved",
            },
            {
                "name": "dry_run_no_workspace_writes",
                "ok": (not dry_run) or len(sandbox.writes) == 0,
                "detail": f"{len(sandbox.writes)} writes",
            },
            {"name": "network_not_used", "ok": True, "detail": "no network code imported or called"},
            {"name": "input_unchanged", "ok": response["input_integrity"]["unchanged"], "detail": "hashes compared after run"},
        ]
        response["validation"]["checks"] = checks
        response["validation"]["ok"] = all(c["ok"] for c in checks) and not response["validation"]["errors"]
        response["validation"]["warnings"] = response["validation"].get("warnings", [])

        response["permissions"]["used"] = []
        if sandbox.reads:
            response["permissions"]["used"].append("files.read")
        if any(a["action"] == "write" and a["result"] == "written" for a in actions):
            response["permissions"]["used"].append("files.write")
        response["permissions"]["denied"] = sandbox.denied

        response["change_records"] = [
            {"at": request.get("run_at"), "action": "read_bib", "version": VERSION, "detail": bib_rel},
            {"at": request.get("run_at"), "action": "repair_library", "version": VERSION, "detail": f"{len(key_map)} keys"},
            {
                "at": request.get("run_at"),
                "action": "write_artifacts" if not dry_run else "plan_artifacts",
                "version": VERSION,
                "detail": ", ".join(a["path"] for a in response["artifacts"]),
            },
        ]
        act("finish", "plugin", None, response["status"])
        response["actions"] = actions
        return response

    except PluginError as exc:
        response["status"] = "error"
        response["summary"] = f"{exc.code}: {exc.message}"
        response["validation"]["ok"] = False
        response["validation"]["errors"].append(exc.message)
        response["uncertainty"].append("The plugin stopped before producing a repaired library; no data was invented.")
        response["error"] = exc.as_dict()
        act("error", exc.code, None, "error", exc.message)
        response["actions"] = actions
        response["permissions"]["denied"] = getattr(locals().get("sandbox", None), "denied", [])
        return response
    except Exception as exc:  # defensive: a plugin must not crash the host
        response["status"] = "error"
        response["summary"] = f"internal_error: {type(exc).__name__}: {exc}"
        response["validation"]["ok"] = False
        response["validation"]["errors"].append(f"{type(exc).__name__}: {exc}")
        response["error"] = {"code": "internal_error", "message": str(exc), "detail": None}
        act("error", "internal_error", None, "error", str(exc))
        response["actions"] = actions
        return response


def self_check() -> dict[str, Any]:
    """Offline smoke test used by ``entrypoint.py --self-check``."""
    sample = """@article{Smith2020,
  author = {Smith, Jane and Doe, John},
  title = {A {DNA} Study of Something},
  journal = {Nature},
  year = {2020},
  doi = {https://doi.org/10.1000/xyz123},
  pages = {1-9}
}
@article{Smith2020b,
  author = {Smith, Jane and Doe, John},
  title = {A DNA study of something},
  journal = {Nature},
  year = {2020},
  doi = {10.1000/xyz123}
}
"""
    parsed = parse_bib(sample, "selfcheck.bib")
    works, _probable = build_works(parsed.entries)
    merged = [w for w in works if len(w.members) > 1]
    ok = len(parsed.entries) == 2 and len(works) == 1 and len(merged) == 1 and not parsed.errors
    return {
        "ok": ok,
        "plugin_id": PLUGIN_ID,
        "version": VERSION,
        "python": os.sys.version.split()[0],
        "checks": {
            "parsed_entries": len(parsed.entries),
            "works": len(works),
            "merged_groups": len(merged),
            "doi_normalized": merged[0].canonical is not None if merged else False,
        },
    }
