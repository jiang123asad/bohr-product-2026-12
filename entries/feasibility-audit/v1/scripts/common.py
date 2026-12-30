"""Shared, dependency-light IO helpers for the Bohr 2026-12 analysis/slides/experiment Skills.

Only the standard library is required. Optional readers (openpyxl, python-pptx,
PyMuPDF) are imported lazily and their absence is reported, never hidden.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

VERSION = "1.0.0"

# --------------------------------------------------------------------------- #
# basic IO
# --------------------------------------------------------------------------- #


def ensure_dir(path: str | os.PathLike) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def sha256_file(path: str | os.PathLike) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def utc_now() -> str:
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch and epoch.isdigit():
        return datetime.fromtimestamp(int(epoch), tz=timezone.utc).isoformat()
    return datetime.now(timezone.utc).isoformat()


def read_text(path: str | os.PathLike, limit: int | None = None) -> str:
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - latin-1 never fails
        text = data.decode("utf-8", errors="replace")
    text = repair_mojibake(text)
    return text if limit is None else text[:limit]


def read_json(path: str | os.PathLike) -> Any:
    return json.loads(read_text(path))


def write_text(path: str | os.PathLike, text: str) -> None:
    ensure_dir(Path(path).parent)
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if hasattr(obj, "item"):
        return json_safe(obj.item())
    return obj


def write_json(path: str | os.PathLike, obj: Any) -> None:
    ensure_dir(Path(path).parent)
    text = json.dumps(json_safe(obj), ensure_ascii=False, indent=2, sort_keys=False)
    Path(path).write_text(text + "\n", encoding="utf-8", newline="\n")


def write_csv(path: str | os.PathLike, rows: Iterable[dict], columns: list[str] | None = None) -> None:
    rows = list(rows)
    if columns is None:
        columns = []
        for row in rows:
            for key in row:
                if key not in columns:
                    columns.append(key)
    ensure_dir(Path(path).parent)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _csv_cell(row.get(k)) for k in columns})


def _csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (dict, list)):
        return json.dumps(json_safe(value), ensure_ascii=False, sort_keys=True)
    return value


def repair_mojibake(text: str) -> str:
    """Repair the common UTF-8-read-as-cp1252/Latin-1 storage fault."""
    if not text:
        return text
    markers = ("Ã", "Â", "Î", "â€", "ï»¿", "¤", "µ")
    if not any(m in text for m in markers):
        return text
    try:
        fixed = text.encode("cp1252", errors="strict").decode("utf-8", errors="strict")
        if sum(fixed.count(ch) for ch in "µμ°±×") >= sum(text.count(ch) for ch in "µμ°±×"):
            return fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    try:
        fixed = text.encode("latin-1", errors="strict").decode("utf-8", errors="strict")
        return fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def rel_to(path: str | os.PathLike, root: str | os.PathLike) -> str:
    try:
        return str(Path(path).resolve().relative_to(Path(root).resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


# --------------------------------------------------------------------------- #
# discovery
# --------------------------------------------------------------------------- #

DATA_SUFFIXES = {".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".json", ".sqlite", ".db", ".sqlite3"}
DOC_SUFFIXES = {".pdf", ".pptx", ".md", ".txt"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}


def iter_files(root: str | os.PathLike) -> list[Path]:
    root = Path(root)
    if not root.exists():
        return []
    files = [p for p in root.rglob("*") if p.is_file() and not p.name.startswith(".")]
    return sorted(files, key=lambda p: str(p).lower())


def paths_from_case(case: Any, keys: tuple[str, ...] = ()) -> list[str]:
    """Collect explicit file paths mentioned in a case, preserving order."""
    found: list[str] = []

    def add(value: Any) -> None:
        if isinstance(value, str):
            s = value.strip()
            if s and ("/" in s or "\\" in s or Path(s).suffix.lower() in DATA_SUFFIXES | DOC_SUFFIXES | IMAGE_SUFFIXES):
                if s not in found:
                    found.append(s)
        elif isinstance(value, dict):
            for k, v in value.items():
                if k.lower() in {"path", "file", "filename", "filepath", "url", "src", "source_file", "attachment"}:
                    add(v)
                elif isinstance(v, (dict, list)):
                    add(v)
        elif isinstance(value, list):
            for item in value:
                add(item)

    stack = [case]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if k.lower() in {"path", "file", "filename", "filepath", "attachment", "attachments",
                                 "files", "data_files", "inputs", "dataset", "datasets", "table",
                                 "tables", "csv", "xlsx", "sqlite", "pdf", "pptx", "template",
                                 "template_path", "source", "sources"}:
                    add(v)
                if isinstance(v, (dict, list)) and len(found) < 200:
                    stack.append(v)
        elif isinstance(node, list):
            stack.extend([x for x in node if isinstance(x, (dict, list))])
    return found


def resolve_path(ref: str, input_dir: Path) -> Path | None:
    p = Path(ref)
    candidates = [p] if p.is_absolute() else [input_dir / p, input_dir / p.name]
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    # case-insensitive fallback
    low = p.name.lower()
    for c in input_dir.rglob("*"):
        if c.is_file() and c.name.lower() == low:
            return c
    return None


def discover_files(input_dir: str | os.PathLike, case: Any, suffixes: set[str]) -> list[Path]:
    input_dir = Path(input_dir)
    ordered: list[Path] = []
    seen: set[str] = set()
    for ref in paths_from_case(case):
        p = resolve_path(ref, input_dir)
        if p and p.suffix.lower() in suffixes:
            key = str(p.resolve()).lower()
            if key not in seen:
                seen.add(key)
                ordered.append(p)
    for p in iter_files(input_dir):
        if p.suffix.lower() in suffixes and p.name.lower() != "case.json" and p.name.lower() != "task.md":
            key = str(p.resolve()).lower()
            if key not in seen:
                seen.add(key)
                ordered.append(p)
    return ordered


def deep_find(obj: Any, names: Iterable[str], max_depth: int = 6) -> Any:
    """Breadth-first search for the first value whose key matches one of names."""
    wanted = {n.lower() for n in names}
    queue: list[tuple[Any, int]] = [(obj, 0)]
    while queue:
        node, depth = queue.pop(0)
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).lower() in wanted and v not in (None, "", [], {}):
                    return v
            if depth < max_depth:
                queue.extend((v, depth + 1) for v in node.values() if isinstance(v, (dict, list)))
        elif isinstance(node, list) and depth < max_depth:
            queue.extend((v, depth + 1) for v in node if isinstance(v, (dict, list)))
    return None


def deep_values(obj: Any, names: Iterable[str]) -> list[Any]:
    wanted = {n.lower() for n in names}
    out: list[Any] = []
    stack = [obj]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).lower() in wanted and v not in (None, "", [], {}):
                    out.append(v)
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            stack.extend([v for v in node if isinstance(v, (dict, list))])
    return out


def text_blob(obj: Any, task_text: str = "", limit: int = 60000) -> str:
    parts: list[str] = [task_text or ""]
    stack = [obj]
    while stack and sum(len(p) for p in parts) < limit:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, str):
                    parts.append(f"{k}: {v}")
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            stack.extend([v for v in node if isinstance(v, (dict, list, str))])
        elif isinstance(node, str):
            parts.append(node)
    return "\n".join(parts)[:limit]


# --------------------------------------------------------------------------- #
# tables
# --------------------------------------------------------------------------- #


@dataclass
class Table:
    name: str
    columns: list[str]
    rows: list[dict[str, Any]]
    source: str
    sheet: str | None = None
    notes: list[str] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.rows)

    def numeric(self, column: str) -> list[float | None]:
        out: list[float | None] = []
        for row in self.rows:
            parsed = parse_cell(row.get(column))
            out.append(parsed["value"] if parsed["value"] is not None else None)
        return out

    def texts(self, column: str) -> list[str]:
        return ["" if row.get(column) is None else str(row.get(column)) for row in self.rows]


def _dedupe_headers(headers: list[str]) -> list[str]:
    out: list[str] = []
    seen: dict[str, int] = {}
    for i, h in enumerate(headers):
        name = (h or "").strip().replace("\ufeff", "")
        if not name:
            name = f"column_{i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}__{seen[name]}"
        else:
            seen[name] = 0
        out.append(name)
    return out


def _decode_bytes(data: bytes) -> tuple[str, str]:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8-replace"


def read_csv_table(path: str | os.PathLike, delimiter: str | None = None) -> Table:
    raw, encoding = _decode_bytes(Path(path).read_bytes())
    raw = repair_mojibake(raw)
    sample = raw[:8192]
    if delimiter is None:
        counts = {d: sample.count(d) for d in [",", ";", "\t", "|"]}
        delimiter = max(counts, key=counts.get) if max(counts.values()) > 0 else ","
    reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
    rows = list(reader)
    notes = [f"encoding={encoding}", f"delimiter={delimiter!r}"]
    if not rows:
        return Table(Path(path).stem, [], [], str(path), notes=notes + ["empty file"])
    header_idx = 0
    for i, row in enumerate(rows[:20]):
        if sum(1 for c in row if str(c).strip()) >= max(2, len(row) // 2):
            header_idx = i
            break
    headers = _dedupe_headers([str(c) for c in rows[header_idx]])
    out: list[dict[str, Any]] = []
    for n, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if not any(str(c).strip() for c in row):
            continue
        vals = list(row) + [""] * max(0, len(headers) - len(row))
        rec = {h: vals[i] for i, h in enumerate(headers)}
        rec["__row__"] = n
        out.append(rec)
    return Table(Path(path).stem, headers, out, str(path), notes=notes)


def read_xlsx_tables(path: str | os.PathLike) -> list[Table]:
    try:
        import openpyxl  # type: ignore
    except Exception:
        return []
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    tables: list[Table] = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            tables.append(Table(ws.title, [], [], str(path), sheet=ws.title, notes=["empty sheet"]))
            continue
        header_idx = 0
        for i, row in enumerate(rows[:20]):
            filled = sum(1 for c in row if c not in (None, ""))
            if filled >= max(2, len(row) // 2):
                header_idx = i
                break
        headers = _dedupe_headers(["" if c is None else str(c) for c in rows[header_idx]])
        out: list[dict[str, Any]] = []
        for n, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
            if not any(c not in (None, "") for c in row):
                continue
            rec = {h: (row[i] if i < len(row) else None) for i, h in enumerate(headers)}
            rec["__row__"] = n
            out.append(rec)
        tables.append(Table(ws.title, headers, out, str(path), sheet=ws.title))
    return tables


def read_sqlite_tables(path: str | os.PathLike, limit: int = 200000) -> list[Table]:
    tables: list[Table] = []
    try:
        con = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    except Exception:
        try:
            con = sqlite3.connect(str(path))
        except Exception:
            return []
    try:
        cur = con.cursor()
        names = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for name in names:
            try:
                cur.execute(f'SELECT * FROM "{name}" LIMIT {int(limit)}')
                cols = [d[0] for d in cur.description]
                rows = []
                for n, tup in enumerate(cur.fetchall(), start=1):
                    rec = {c: tup[i] for i, c in enumerate(cols)}
                    rec["__row__"] = n
                    rows.append(rec)
                tables.append(Table(name, cols, rows, str(path), sheet=name))
            except Exception as exc:
                tables.append(Table(name, [], [], str(path), sheet=name, notes=[f"read error: {exc}"]))
    finally:
        con.close()
    return tables


def read_json_tables(path: str | os.PathLike) -> list[Table]:
    obj = read_json(path)
    records: list[dict] | None = None
    name = Path(path).stem
    if isinstance(obj, list) and all(isinstance(x, dict) for x in obj):
        records = obj
    elif isinstance(obj, dict):
        for key in ("records", "rows", "data", "items", "observations", "measurements", "table"):
            val = obj.get(key)
            if isinstance(val, list) and all(isinstance(x, dict) for x in val):
                records = val
                break
            if isinstance(val, dict) and all(isinstance(v, list) for v in val.values()):
                keys = list(val.keys())
                length = min(len(v) for v in val.values())
                records = [{k: val[k][i] for k in keys} for i in range(length)]
                break
        if records is None and all(isinstance(v, list) for v in obj.values()) and obj:
            keys = list(obj.keys())
            length = min(len(v) for v in obj.values())
            records = [{k: obj[k][i] for k in keys} for i in range(length)]
    if records is None:
        return []
    columns: list[str] = []
    for rec in records[:50]:
        for k in rec:
            if k not in columns:
                columns.append(k)
    rows = []
    for n, rec in enumerate(records, start=1):
        row = {c: rec.get(c) for c in columns}
        row["__row__"] = n
        rows.append(row)
    return [Table(name, columns, rows, str(path))]


def read_tables(path: str | os.PathLike) -> list[Table]:
    suffix = Path(path).suffix.lower()
    try:
        if suffix in {".csv", ".tsv", ".txt", ".dat"}:
            return [read_csv_table(path, "\t" if suffix == ".tsv" else None)]
        if suffix in {".xlsx", ".xlsm"}:
            return read_xlsx_tables(path)
        if suffix in {".sqlite", ".db", ".sqlite3"}:
            return read_sqlite_tables(path)
        if suffix == ".json":
            return read_json_tables(path)
    except Exception as exc:
        return [Table(Path(path).stem, [], [], str(path), notes=[f"unreadable: {exc}"])]
    return []


# --------------------------------------------------------------------------- #
# value parsing
# --------------------------------------------------------------------------- #

MISSING_TOKENS = {
    "", "na", "n/a", "n.a.", "nan", "null", "none", "nil", "-", "--", "---", "—", "?",
    "missing", "not available", "not measured", "not tested", "no data", "undefined",
    "未测", "未检测", "未测量", "缺失", "无数据", "/", ".",
}
CENSORED_TOKENS = {
    "nd", "n.d.", "n.d", "bdl", "bql", "lod", "loq", "<lod", "<loq", "not detected",
    "not detectable", "below detection", "below detection limit", "below loq",
    "未检出", "低于检出限", "低于定量限", "未测出",
}
SENTINEL_VALUES = {-999.0, -9999.0, -99999.0, -8888.0, -7777.0}

UNIT_ALIASES = {
    "μ": "µ", "u": "µ", "ug": "µg", "um": "µm", "ul": "µl", "umol": "µmol",
    "mcg": "µg", "ml": "ml", "l": "l", "sec": "s", "secs": "s", "second": "s",
    "seconds": "s", "minute": "min", "minutes": "min", "hr": "h", "hrs": "h",
    "hour": "h", "hours": "h", "day": "d", "days": "d", "c": "°c", "f": "°f",
    "k": "k", "kelvin": "k", "celsius": "°c", "fahrenheit": "°f",
}

UNIT_BASE: dict[str, tuple[str, float]] = {
    # mass, base g
    "kg": ("mass", 1e3), "g": ("mass", 1.0), "mg": ("mass", 1e-3), "µg": ("mass", 1e-6),
    "ng": ("mass", 1e-9), "pg": ("mass", 1e-12),
    # volume, base L
    "l": ("volume", 1.0), "ml": ("volume", 1e-3), "µl": ("volume", 1e-6), "nl": ("volume", 1e-9),
    # length, base m
    "km": ("length", 1e3), "m": ("length", 1.0), "cm": ("length", 1e-2), "mm": ("length", 1e-3),
    "µm": ("length", 1e-6), "nm": ("length", 1e-9),
    # amount, base mol
    "mol": ("amount", 1.0), "mmol": ("amount", 1e-3), "µmol": ("amount", 1e-6), "nmol": ("amount", 1e-9),
    # mass concentration, base g/L
    "g/l": ("mass/volume", 1.0), "mg/l": ("mass/volume", 1e-3), "µg/l": ("mass/volume", 1e-6),
    "ng/l": ("mass/volume", 1e-9), "mg/ml": ("mass/volume", 1.0), "µg/ml": ("mass/volume", 1e-3),
    "ng/ml": ("mass/volume", 1e-6), "g/ml": ("mass/volume", 1e3),
    # mass fraction, base g/kg
    "g/kg": ("mass/mass", 1.0), "mg/kg": ("mass/mass", 1e-3), "µg/kg": ("mass/mass", 1e-6),
    "µg/g": ("mass/mass", 1e-3), "mg/g": ("mass/mass", 1.0), "ng/g": ("mass/mass", 1e-6),
    # amount concentration, base mol/L
    "mol/l": ("amount/volume", 1.0), "mmol/l": ("amount/volume", 1e-3),
    "µmol/l": ("amount/volume", 1e-6), "nmol/l": ("amount/volume", 1e-9),
    # misc
    "%": ("fraction", 0.01), "ppm": ("fraction", 1e-6), "ppb": ("fraction", 1e-9),
    "pa": ("pressure", 1.0), "kpa": ("pressure", 1e3), "mpa": ("pressure", 1e6),
    "bar": ("pressure", 1e5), "atm": ("pressure", 101325.0),
    "s": ("time", 1.0), "min": ("time", 60.0), "h": ("time", 3600.0), "d": ("time", 86400.0),
    "°c": ("temperature", 1.0), "°f": ("temperature", 1.0), "k": ("temperature", 1.0),
    "rpm": ("frequency", 1.0), "hz": ("frequency", 1.0),
}

_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_NUM_UNIT_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([^\d\s].*?)?\s*$"
)
_CENSOR_RE = re.compile(r"^\s*(?:<|<=|≤|>|>=|≥)\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(.*)$")


def normalize_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    u = unicodedata.normalize("NFKC", str(unit)).strip()
    u = u.replace("μ", "µ").replace("Âµ", "µ").replace("Â", "")
    u = u.replace(" ", "").replace("·", "/").replace("^", "")
    low = u.lower()
    low = UNIT_ALIASES.get(low, low)
    if low in {"mg/l", "mg·l-1", "mg.l-1", "mg/l-1"}:
        return "mg/l"
    return low


def parse_cell(raw: Any, extra_missing: Iterable[str] = (), sentinel_values: Iterable[float] | None = None) -> dict[str, Any]:
    """Parse one raw cell without guessing.

    Returns keys: raw, text, value, unit, numeric, missing_kind, bound, note.
    missing_kind: empty|declared|sentinel|censored_lower|censored_upper|non_numeric.
    """
    result = {"raw": raw, "text": None, "value": None, "unit": None, "numeric": False,
              "missing_kind": None, "bound": None, "note": None}
    if raw is None:
        result["missing_kind"] = "empty"
        return result
    if isinstance(raw, bool):
        result["text"] = str(raw)
        return result
    if isinstance(raw, (int, float)):
        val = float(raw)
        result["value"] = val
        result["numeric"] = True
        if val in (sentinel_values or SENTINEL_VALUES):
            result["missing_kind"] = "sentinel"
            result["value"] = None
            result["numeric"] = False
            result["note"] = "common missing sentinel; treated as missing, not a measurement"
        return result
    text = str(raw).strip()
    result["text"] = text
    if text == "":
        result["missing_kind"] = "empty"
        return result
    low = text.lower()
    declared = {str(x).strip().lower() for x in extra_missing}
    if low in declared:
        result["missing_kind"] = "declared"
        return result
    if low in MISSING_TOKENS or text in MISSING_TOKENS:
        result["missing_kind"] = "declared" if low in declared else "declared"
        return result
    if low in CENSORED_TOKENS:
        result["missing_kind"] = "censored_lower"
        result["unit"] = None
        return result
    if low.startswith("<") or low.startswith("≤"):
        m = _CENSOR_RE.match(text)
        if m:
            result["bound"] = float(m.group(1))
            result["unit"] = normalize_unit(m.group(2)) if m.group(2) else None
            result["missing_kind"] = "censored_lower"
            return result
    if low.startswith(">") or low.startswith("≥"):
        m = _CENSOR_RE.match(text)
        if m:
            result["bound"] = float(m.group(1))
            result["unit"] = normalize_unit(m.group(2)) if m.group(2) else None
            result["missing_kind"] = "censored_upper"
            return result
    cleaned = text.replace(",", "") if re.match(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$", text) else text
    if _NUM_RE.match(cleaned):
        val = float(cleaned)
        result["value"] = val
        result["numeric"] = True
        if val in (sentinel_values or SENTINEL_VALUES):
            result["missing_kind"] = "sentinel"
            result["value"] = None
            result["numeric"] = False
            result["note"] = "common missing sentinel; treated as missing, not a measurement"
        elif val == 0:
            result["note"] = "true numeric zero"
        return result
    m = _NUM_UNIT_RE.match(cleaned)
    if m and m.group(2):
        unit = normalize_unit(m.group(2))
        if unit and (unit in UNIT_BASE or unit in {"mg/l", "µg/ml", "mg/kg"}):
            result["value"] = float(m.group(1))
            result["unit"] = unit
            result["numeric"] = True
            return result
    return result


def unit_family(unit: str | None) -> str | None:
    if not unit:
        return None
    return UNIT_BASE.get(unit, (None, None))[0] if unit in UNIT_BASE else None


def convert_value(value: float, from_unit: str | None, to_unit: str | None) -> tuple[float | None, bool, str]:
    """Return (converted, exact_compatible, note). Affine temperature handled."""
    fu, tu = normalize_unit(from_unit), normalize_unit(to_unit)
    if fu == tu or tu is None:
        return value, True, "no conversion"
    if fu is None or tu is None:
        return None, False, "unit unknown"
    if fu in {"°c", "°f", "k"} and tu in {"°c", "°f", "k"}:
        c = value if fu == "°c" else (value - 32) * 5 / 9 if fu == "°f" else value - 273.15
        out = c if tu == "°c" else c * 9 / 5 + 32 if tu == "°f" else c + 273.15
        return out, True, f"temperature {fu}->{tu}"
    fam_f, fac_f = UNIT_BASE.get(fu, (None, None))
    fam_t, fac_t = UNIT_BASE.get(tu, (None, None))
    if fam_f and fam_f == fam_t and fac_t:
        return value * fac_f / fac_t, True, f"{fu}->{tu} factor={fac_f / fac_t:g}"
    # mass concentration equivalence mg/L == µg/mL etc.
    if fam_f == "mass/volume" and fam_t == "mass/volume" and fac_t:
        return value * fac_f / fac_t, True, f"{fu}->{tu} factor={fac_f / fac_t:g}"
    return None, False, f"incompatible units {fu}->{tu}"


DATE_FORMATS = [
    "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d",
    "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y",
    "%d.%m.%Y", "%m.%d.%Y",
    "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S",
    "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M",
    "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y",
]


def parse_date(text: str, order: str | None = None) -> tuple[datetime | None, bool, str]:
    """Parse a date; returns (datetime, ambiguous, note)."""
    s = str(text).strip()
    if not s:
        return None, False, "empty"
    if re.match(r"^\d{5}(\.\d+)?$", s):
        try:
            serial = float(s)
            base = datetime(1899, 12, 30)
            return base.fromordinal(base.toordinal() + int(serial)), False, "excel serial"
        except Exception:
            pass
    candidates: list[tuple[datetime, str]] = []
    for fmt in DATE_FORMATS:
        try:
            candidates.append((datetime.strptime(s, fmt), fmt))
        except ValueError:
            continue
    if not candidates:
        return None, False, "unparsed"
    ambiguous = False
    if order and order.lower().startswith("d"):
        chosen = next((c for c in candidates if c[1].startswith("%d")), candidates[0])
    elif order and order.lower().startswith("m"):
        chosen = next((c for c in candidates if c[1].startswith("%m")), candidates[0])
    else:
        # ISO-like formats win; otherwise a day/month vs month/day pair is ambiguous
        iso = [c for c in candidates if c[1].startswith("%Y")]
        chosen = iso[0] if iso else candidates[0]
        slash_pairs = {c[1] for c in candidates if c[1] in {"%d/%m/%Y", "%m/%d/%Y"}}
        if len(slash_pairs) == 2:
            ambiguous = True
    return chosen[0], ambiguous, chosen[1]


def infer_type(values: list[Any], extra_missing: Iterable[str] = ()) -> dict[str, Any]:
    total = len(values)
    parsed = [parse_cell(v, extra_missing) for v in values]
    missing = sum(1 for p in parsed if p["missing_kind"] in {"empty", "declared", "sentinel"})
    censored = sum(1 for p in parsed if p["missing_kind"] in {"censored_lower", "censored_upper"})
    numeric = sum(1 for p in parsed if p["numeric"])
    dates = 0
    ambiguous_dates = 0
    non_missing = [p for p in parsed if p["missing_kind"] not in
                   {"empty", "declared", "sentinel", "censored_lower", "censored_upper"}]
    for p in non_missing:
        if p["text"]:
            dt, amb, _ = parse_date(p["text"])
            if dt is not None:
                dates += 1
                ambiguous_dates += int(amb)
    denom = max(1, len(non_missing))
    numeric_rate = numeric / denom
    date_rate = dates / denom
    uniq = len({str(p["text"]).strip().lower() for p in non_missing if p["text"]})
    if date_rate >= 0.8:
        kind = "date"
    elif numeric_rate >= 0.9:
        kind = "number"
    elif numeric_rate >= 0.2:
        kind = "mixed"
    elif uniq <= max(20, int(0.2 * denom)):
        kind = "categorical"
    else:
        kind = "text"
    return {
        "n": total, "missing": missing, "censored": censored, "numeric": numeric,
        "dates": dates, "ambiguous_dates": ambiguous_dates, "unique": uniq,
        "inferred_type": kind, "numeric_rate": round(numeric_rate, 3),
    }


# --------------------------------------------------------------------------- #
# result contract
# --------------------------------------------------------------------------- #

CONTRACT_TYPE_MAP = {
    "object": "dict", "dict": "dict", "map": "dict", "mapping": "dict", "record": "dict",
    "对象": "dict", "键值": "dict",
    "array": "list", "list": "list", "items": "list", "collection": "list",
    "数组": "list", "列表": "list",
    "string": "str", "str": "str", "text": "str", "字符串": "str", "文本": "str",
    "number": "number", "float": "number", "double": "number", "数字": "number", "数值": "number",
    "int": "int", "integer": "int", "整数": "int",
    "bool": "bool", "boolean": "bool", "布尔": "bool",
    "null": "null", "none": "null", "any": "any",
}

CONTRACT_ARTIFACT_HINTS = {
    "review": "review.json / review.md", "scorecard": "scorecard.csv",
    "counts": "result.json counts", "blockers": "blockers.csv",
    "resource_status": "resource_status.csv", "feasibility_matrix": "feasibility_matrix.csv",
    "budget": "budget.csv", "risk_register": "risk_register.csv",
    "gaps": "gaps.csv", "uncertainties": "uncertainty.csv", "timeline": "scorecard.csv / review.md",
    "recommendation": "review.md / scorecard.csv", "evidence": "result.json evidence",
    "contract_checklist": "contract_checklist.json",
}

CONTRACT_ALIASES = {
    "review": "review", "reviews": "review", "plan_reviews": "review", "plan_review": "review",
    "feasibility_review": "review", "feasibility_report": "review", "review_report": "review",
    "scorecard": "scorecard", "score_card": "scorecard", "scores": "scorecard",
    "plan_scores": "scorecard", "score_summary": "scorecard", "scores_by_plan": "scorecard",
    "per_plan": "scorecard", "plan_results": "scorecard", "plan_comparison": "scorecard",
    "feasibility_scores": "scorecard", "scores_table": "scorecard",
    "counts": "counts", "summary_counts": "counts", "statistics": "counts", "stats": "counts",
    "blockers": "blockers", "blocking_items": "blockers", "critical_blockers": "blockers",
    "blocking_issues": "blockers", "blocker_list": "blockers",
    "resource_status": "resource_status", "resource_statuses": "resource_status",
    "resources": "resource_status", "resource_check": "resource_status",
    "resource_table": "resource_status", "resource_assessment": "resource_status",
    "resource_requirements": "resource_status", "resource_plan": "resource_status",
    "feasibility_matrix": "feasibility_matrix", "matrix": "feasibility_matrix",
    "category_matrix": "feasibility_matrix", "review_matrix": "feasibility_matrix",
    "recommendation": "recommendation", "recommended_plan": "recommendation",
    "recommendation_result": "recommendation", "verdict": "recommendation",
    "overall_decision": "recommendation", "decision_summary": "recommendation",
    "feasibility_verdict": "recommendation", "overall_feasibility": "recommendation",
    "gaps": "gaps", "missing": "gaps", "missing_info": "gaps", "missing_information": "gaps",
    "information_gaps": "gaps", "open_questions": "gaps", "unknowns": "gaps",
    "missing_items": "gaps", "information_needs": "gaps",
    "uncertainties": "uncertainties", "uncertainty": "uncertainty", "caveats": "uncertainties",
    "assumptions": "uncertainties", "confirmation_items": "uncertainties",
    "confirmations": "uncertainties", "needs_confirmation": "uncertainties",
    "expert_confirmation": "uncertainties", "expert_confirmations": "uncertainties",
    "risk_register": "risk_register", "risks": "risk_register", "risk_assessment": "risk_register",
    "risk_analysis": "risk_register", "risk_register_table": "risk_register",
    "budget": "budget", "budget_check": "budget", "cost_breakdown": "budget", "costs": "budget",
    "cost_estimate": "budget", "budget_summary": "budget", "cost_summary": "budget",
    "timeline": "timeline", "schedule": "timeline", "time_plan": "timeline", "time_check": "timeline",
    "timeline_summary": "timeline", "schedule_summary": "timeline",
    "evidence": "evidence", "evidence_index": "evidence", "sources": "sources",
    "contract_checklist": "contract_checklist", "contract_selfcheck": "contract_selfcheck",
    "contract_compliance": "contract_compliance", "validation": "validation",
    "self_check": "contract_checklist",
    "artifacts": "artifacts", "change_records": "change_records", "summary": "summary",
    "status": "status", "case_id": "case_id", "challenge_id": "challenge_id",
}


def _norm_key(key: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in str(key).lower()).strip("_")


def contract_expected_type(spec: Any) -> str:
    """Map a loose output_contract type description to dict/list/str/number/int/bool/null/any."""
    if spec is None:
        return "any"
    if isinstance(spec, list):
        return "list"
    if isinstance(spec, dict):
        inner = spec.get("type") or spec.get("kind") or spec.get("format") or spec.get("value")
        if inner is None:
            return "dict"
        return contract_expected_type(inner)
    if isinstance(spec, bool):
        return "bool"
    if isinstance(spec, str):
        s = spec.strip().lower()
        if "[]" in s or s.startswith(("array", "list", "数组", "列表")):
            return "list"
        for token in ("array", "list", "object", "dict", "mapping", "string", "text",
                      "integer", "int", "number", "float", "boolean", "bool", "null", "any",
                      "数组", "列表", "对象", "键值", "字符串", "文本", "整数", "数字", "数值", "布尔"):
            if token in s:
                return CONTRACT_TYPE_MAP.get(token, "any")
        return "any"
    return "any"


def value_type_name(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, list):
        return "list"
    if isinstance(value, str):
        return "str"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "number"
    if value is None:
        return "null"
    return type(value).__name__


def check_output_contract(contract: Any, result: dict) -> dict:
    """Recompute the output_contract field self-check from a written result."""
    result = result or {}
    if contract is None:
        keys: list = []
        spec_map: dict = {}
    elif isinstance(contract, dict):
        keys = list(contract.keys())
        spec_map = contract
    elif isinstance(contract, list):
        keys = [str(k) for k in contract]
        spec_map = {}
    elif isinstance(contract, str):
        keys = [contract]
        spec_map = {}
    else:
        keys, spec_map = [], {}
    compliance = result.get("contract_compliance") or {}
    mapped_map = compliance.get("mapped") or {}
    entries: list[dict] = []
    for key in keys:
        key_s = str(key)
        spec = spec_map.get(key, spec_map.get(key_s)) if isinstance(spec_map, dict) else None
        expected = contract_expected_type(spec)
        mapped = mapped_map.get(key_s)
        if mapped is None:
            nk = _norm_key(key_s)
            alias = CONTRACT_ALIASES.get(nk)
            if alias and alias in result:
                mapped = alias
            elif key_s in result:
                mapped = key_s
            else:
                for rk in result:
                    if _norm_key(rk) == nk:
                        mapped = rk
                        break
        value = result.get(mapped) if mapped is not None and mapped in result else None
        present = mapped is not None and mapped in result and value is not None
        actual = value_type_name(value) if present else "missing"
        if expected == "any":
            type_ok = True
        elif expected == "number":
            type_ok = actual in {"number", "int"}
        elif expected == "int":
            type_ok = actual == "int" or (actual == "number" and isinstance(value, float) and value.is_integer())
        elif expected == "bool":
            type_ok = actual == "bool"
        else:
            type_ok = actual == expected
        empty = bool(present and value in ([], {}, ""))
        ok = bool(present and type_ok)
        note = ""
        if not present:
            note = "missing from result.json"
        elif not type_ok:
            note = f"expected {expected}, got {actual}"
        elif empty:
            note = "present but empty"
        entries.append({
            "field": key_s, "expected_type": expected, "mapped_to": mapped,
            "present": bool(present), "actual_type": actual, "empty": bool(empty),
            "ok": ok, "artifact": CONTRACT_ARTIFACT_HINTS.get(_norm_key(key_s), ""),
            "note": note,
        })
    failed = [e for e in entries if not e["ok"]]
    summary = {
        "total": len(entries), "ok": len(entries) - len(failed), "failed": len(failed),
        "empty": sum(1 for e in entries if e["empty"]),
        "unmapped": sum(1 for e in entries if e["mapped_to"] is None),
        "failed_fields": [e["field"] for e in failed],
        "contract_type": type(contract).__name__ if contract is not None else "none",
    }
    return {"entries": entries, "summary": summary}


class ResultBuilder:
    def __init__(self, case: dict, challenge_id: str, out_dir: str | os.PathLike, input_dir: str | os.PathLike):
        self.case = case if isinstance(case, dict) else {}
        self.challenge_id = challenge_id
        self.out_dir = Path(out_dir)
        self.input_dir = Path(input_dir)
        self.data: dict[str, Any] = {
            "case_id": self.case.get("case_id") or self.case.get("id") or "unknown",
            "challenge_id": challenge_id,
            "status": "partial",
            "output_contract": self.case.get("output_contract"),
            "summary": "",
            "artifacts": [],
            "evidence": [],
            "uncertainty": [],
            "missing": [],
            "sources": [],
            "change_records": [],
            "validation": {"ok": True, "errors": []},
        }

    def add_artifact(self, path: str | os.PathLike, kind: str, note: str = "") -> dict:
        p = Path(path)
        rec = {"path": rel_to(p, self.out_dir) if p.exists() else str(p), "kind": kind,
               "sha256": sha256_file(p) if p.exists() else None, "bytes": p.stat().st_size if p.exists() else None}
        if note:
            rec["note"] = note
        self.data["artifacts"].append(rec)
        return rec

    def add_source(self, path: str | os.PathLike, status: str = "ok", note: str = "") -> dict:
        p = Path(path)
        rec = {"path": rel_to(p, self.input_dir), "sha256": sha256_file(p) if p.exists() else None, "status": status}
        if note:
            rec["note"] = note
        self.data["sources"].append(rec)
        return rec

    def add_evidence(self, claim: str, source: str, locator: str, quote: str | None = None) -> None:
        rec = {"claim": claim, "source": source, "locator": locator}
        if quote:
            rec["quote"] = quote[:500]
        self.data["evidence"].append(rec)

    def apply_contract(self, known: dict[str, str] | None = None) -> None:
        known = known or {}
        contract = self.case.get("output_contract")
        compliance = {"mapped": {}, "unmapped": [], "contract_type": type(contract).__name__ if contract is not None else "none"}
        if isinstance(contract, dict):
            keys = list(contract.keys())
        elif isinstance(contract, list):
            keys = [str(k) for k in contract]
        elif isinstance(contract, str):
            keys = [contract]
        else:
            keys = []
        for key in keys:
            key_s = str(key)
            norm = _norm_key(key_s)
            target = known.get(norm, known.get(key_s, None))
            if not target:
                target = CONTRACT_ALIASES.get(norm)
            if target and target in self.data:
                self.data[key_s] = self.data[target]
                compliance["mapped"][key_s] = target
            elif target:
                self.data.setdefault(key_s, None)
                compliance["mapped"][key_s] = target
            else:
                self.data.setdefault(key_s, None)
                compliance["unmapped"].append(key_s)
        self.data["contract_compliance"] = compliance

    def check_contract(self) -> dict:
        """Recompute output_contract field presence/type and store it in result.json."""
        checklist = check_output_contract(self.case.get("output_contract"), self.data)
        self.data["contract_selfcheck"] = checklist
        return checklist

    def finish(self, status: str, summary: str) -> None:
        self.data["status"] = status
        self.data["summary"] = summary
        self.data["change_records"].append({"at": utc_now(), "action": "result written", "version": VERSION})

    def write(self, path: str | os.PathLike | None = None) -> Path:
        target = Path(path) if path else self.out_dir / "result.json"
        write_json(target, self.data)
        return target


def load_case(input_path: str | os.PathLike) -> tuple[dict, str]:
    p = Path(input_path)
    if not p.exists():
        return {}, f"case file not found: {p}"
    try:
        obj = read_json(p)
    except Exception as exc:
        return {}, f"case file unreadable: {exc}"
    if not isinstance(obj, dict):
        return {}, "case.json is not a JSON object"
    return obj, ""


def load_task(path: str | os.PathLike | None) -> str:
    if not path:
        return ""
    p = Path(path)
    if not p.exists():
        return ""
    if p.suffix.lower() == ".pdf":
        return extract_pdf_text(p)[0]
    return read_text(p)


def extract_pdf_text(path: str | os.PathLike) -> tuple[str, list[dict]]:
    """Extract text page by page. Returns (text, pages). Tries PyMuPDF then pypdf."""
    pages: list[dict] = []
    try:
        import pymupdf  # type: ignore
        doc = pymupdf.open(str(path))
        for i, page in enumerate(doc, start=1):
            txt = page.get_text("text") or ""
            pages.append({"page": i, "text": txt, "chars": len(txt)})
        return "\n".join(f"\n===== PAGE {p['page']} =====\n{p['text']}" for p in pages), pages
    except Exception:
        pass
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(str(path))
        for i, page in enumerate(reader.pages, start=1):
            txt = page.extract_text() or ""
            pages.append({"page": i, "text": txt, "chars": len(txt)})
        return "\n".join(f"\n===== PAGE {p['page']} =====\n{p['text']}" for p in pages), pages
    except Exception as exc:
        return "", [{"page": 0, "text": "", "error": str(exc)}]


def find_number_tokens(text: str) -> list[str]:
    return re.findall(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?(?:\s?[eE][-+]?\d+)?%?", text or "")


def numbers_in_text(text: str) -> set[str]:
    out = set()
    for tok in find_number_tokens(text):
        t = tok.replace(" ", "").replace("+", "")
        try:
            val = float(t.rstrip("%"))
        except ValueError:
            continue
        out.add(f"{val:.6g}")
    return out


def summary_stats(values: list[float]) -> dict[str, Any]:
    vals = sorted(v for v in values if v is not None and math.isfinite(v))
    n = len(vals)
    if n == 0:
        return {"n": 0}
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / (n - 1) if n > 1 else 0.0
    sd = math.sqrt(var)
    def quantile(q: float) -> float:
        if n == 1:
            return vals[0]
        pos = (n - 1) * q
        lo, hi = math.floor(pos), math.ceil(pos)
        return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)
    return {"n": n, "mean": mean, "sd": sd, "se": sd / math.sqrt(n) if n else None,
            "median": quantile(0.5), "q1": quantile(0.25), "q3": quantile(0.75),
            "min": vals[0], "max": vals[-1], "range": vals[-1] - vals[0]}


def welch_anova(groups: list[list[float]]) -> dict[str, Any]:
    """Welch's ANOVA (no scipy). Returns F, df1, df2, p via scipy if available."""
    groups = [g for g in groups if len(g) >= 2]
    k = len(groups)
    if k < 2:
        return {"ok": False, "reason": "need at least two groups with n>=2"}
    n = [len(g) for g in groups]
    m = [sum(g) / len(g) for g in groups]
    v = [sum((x - mi) ** 2 for x in g) / (len(g) - 1) for g, mi in zip(groups, m)]
    w = [ni / vi if vi > 0 else 0.0 for ni, vi in zip(n, v)]
    sw = sum(w)
    if sw == 0:
        return {"ok": False, "reason": "zero within-group variance"}
    mw = sum(wi * mi for wi, mi in zip(w, m)) / sw
    num = sum(wi * (mi - mw) ** 2 for wi, mi in zip(w, m)) / (k - 1)
    lam = sum((1 - wi / sw) ** 2 / (ni - 1) for wi, ni in zip(w, n))
    den = 1 + 2 * (k - 2) / (k ** 2 - 1) * lam
    f = num / den
    df1 = k - 1
    df2 = (k ** 2 - 1) / (3 * lam) if lam > 0 else float("inf")
    p = None
    try:
        from scipy import stats  # type: ignore
        p = float(stats.f.sf(f, df1, df2))
    except Exception:
        p = None
    return {"ok": True, "F": f, "df1": df1, "df2": df2, "p": p, "method": "Welch ANOVA"}


def cronbach_alpha(matrix: list[list[float]]) -> float | None:
    """matrix: rows=items, cols=subjects."""
    if not matrix or len(matrix) < 2:
        return None
    k = len(matrix)
    n = len(matrix[0])
    if n < 2:
        return None
    item_vars = []
    for row in matrix:
        m = sum(row) / n
        item_vars.append(sum((x - m) ** 2 for x in row) / (n - 1))
    totals = [sum(matrix[i][j] for i in range(k)) for j in range(n)]
    mt = sum(totals) / n
    total_var = sum((x - mt) ** 2 for x in totals) / (n - 1)
    if total_var == 0:
        return None
    return k / (k - 1) * (1 - sum(item_vars) / total_var)
