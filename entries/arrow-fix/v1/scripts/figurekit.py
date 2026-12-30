"""Shared, dependency-light helpers for the scientific-graphics Skill packages.

Only stdlib is required.  Optional accelerators:
  * PyMuPDF (fitz)  -> SVG rasterisation / SVG->PDF
  * Pillow          -> PNG metadata, TIFF/PNG handling
  * fontTools       -> real glyph-coverage checks
  * matplotlib      -> plot generation in S02/S04/S05/S06

Every helper degrades honestly: if an optional library is missing the caller
gets ``None``/``False`` plus a reason string, never a fabricated success.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

SKILL_VERSION = "1.1.0"


# --------------------------------------------------------------------------- #
# basic IO
# --------------------------------------------------------------------------- #
def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path, obj) -> str:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    return str(path)


def write_text(path, text: str) -> str:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return str(path)


def rel(path, base) -> str:
    try:
        return os.path.relpath(str(path), str(base)).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")


def safe_name(name: str, default="figure") -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or "")).strip("._")
    return name or default


# --------------------------------------------------------------------------- #
# case loading / path discovery
# --------------------------------------------------------------------------- #
def load_case(path) -> dict:
    obj = read_json(path, None)
    if isinstance(obj, dict):
        return obj
    return {"case_id": "unknown-case", "_case_read_error": str(path)}


def case_get(case: dict, *keys, default=None):
    """Case-insensitive lookup over several candidate keys."""
    if not isinstance(case, dict):
        return default
    lower = {str(k).lower(): k for k in case.keys()}
    for key in keys:
        if key in case:
            return case[key]
        k = lower.get(str(key).lower())
        if k is not None:
            return case[k]
    return default


def case_id_of(case: dict) -> str:
    for key in ("case_id", "caseId", "id", "name", "task_id"):
        v = case_get(case, key)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v)
    return "unknown-case"


def _path_from_value(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for k in ("path", "file", "filename", "src", "href", "uri"):
            if isinstance(value.get(k), str):
                return value[k]
    return None


def resolve_path(value, input_dir, extra_bases=()):
    """Resolve a path from a case field against sensible bases."""
    p = _path_from_value(value)
    if not p:
        return None
    p = os.path.expanduser(str(p))
    candidates = []
    if os.path.isabs(p):
        candidates.append(p)
    else:
        for base in (input_dir, Path(input_dir).parent, "/input", *extra_bases, os.getcwd()):
            if base:
                candidates.append(os.path.join(str(base), p))
        candidates.append(p)
    for c in candidates:
        if c and os.path.exists(c):
            return os.path.abspath(c)
    return os.path.abspath(os.path.join(str(input_dir), p)) if not os.path.isabs(p) else p


def list_files(root, exts=(), recursive=True):
    out = []
    root = Path(root)
    if not root.exists():
        return out
    it = root.rglob("*") if recursive else root.glob("*")
    for p in it:
        if p.is_file() and (not exts or p.suffix.lower() in {e.lower() for e in exts}):
            out.append(str(p))
    return sorted(out)


def first_existing(paths):
    for p in paths:
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    return None


def find_in_dir(root, names, exts=()):
    root = Path(root)
    for n in names:
        p = root / n
        if p.is_file():
            return str(p)
    files = list_files(root, exts or ())
    # shallow first
    files.sort(key=lambda p: (len(Path(p).parts), p.lower()))
    return files[0] if files else None


def read_table(path):
    """Return (rows, columns, delimiter, encoding). rows are dicts, best effort."""
    import csv

    raw = Path(path).read_bytes()
    text = None
    used = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            used = enc
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError(f"cannot decode {path}")
    # delimiter sniff on first non-empty line
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    delim = ","
    counts = {d: first.count(d) for d in (",", "\t", ";", "|")}
    if max(counts.values(), default=0) > 0:
        delim = max(counts, key=counts.get)
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    rows = []
    for row in reader:
        rows.append({(k.strip() if isinstance(k, str) else k): (v.strip() if isinstance(v, str) else v)
                     for k, v in row.items() if k is not None})
    cols = list(reader.fieldnames or [])
    return rows, cols, delim, used


def to_float(v, default=None):
    if v is None:
        return default
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip().replace(",", "")
    if not s:
        return default
    m = re.match(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", s)
    if not m:
        return default
    try:
        return float(m.group(0))
    except ValueError:
        return default


def nice_number(x: float) -> float:
    """1/2/5 x 10^n at or below x (for scale bars / ticks)."""
    if x <= 0 or not math.isfinite(x):
        return 1.0
    exp = math.floor(math.log10(x))
    base = 10 ** exp
    for m in (5.0, 2.0, 1.0):
        if x >= m * base:
            return m * base
    return 1.0 * base


# --------------------------------------------------------------------------- #
# colours
# --------------------------------------------------------------------------- #
CSS_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000",
    "blue": "#0000ff", "yellow": "#ffff00", "cyan": "#00ffff", "magenta": "#ff00ff",
    "gray": "#808080", "grey": "#808080", "orange": "#ffa500", "purple": "#800080",
    "none": None, "transparent": None,
}


def parse_color(value):
    """Return (#rrggbb, alpha) or (None, alpha)."""
    if value is None:
        return None, 1.0
    s = str(value).strip().lower()
    if s in ("none", "transparent", ""):
        return None, 0.0 if s == "transparent" else 1.0
    if s in CSS_COLORS:
        return CSS_COLORS[s], 1.0
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 6:
            return "#" + h, 1.0
        if len(h) == 8:
            return "#" + h[:6], int(h[6:8], 16) / 255
    m = re.match(r"rgba?\(([^)]+)\)", s)
    if m:
        parts = [p.strip() for p in m.group(1).split(",")]
        if len(parts) >= 3:
            rgb = []
            for p in parts[:3]:
                if p.endswith("%"):
                    rgb.append(round(float(p[:-1]) * 2.55))
                else:
                    rgb.append(round(float(p)))
            a = float(parts[3]) if len(parts) > 3 else 1.0
            return "#%02x%02x%02x" % tuple(max(0, min(255, v)) for v in rgb), a
    return None, 1.0


def color_rgb(hexcolor):
    c, _ = parse_color(hexcolor)
    if not c:
        return None
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def color_distance(a, b):
    ra, rb = color_rgb(a), color_rgb(b)
    if ra is None or rb is None:
        return 1e9
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(ra, rb)))


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def luminance(hexcolor):
    rgb = color_rgb(hexcolor)
    if rgb is None:
        return None
    vals = []
    for v in rgb:
        s = v / 255
        vals.append(s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


# --------------------------------------------------------------------------- #
# SVG geometry
# --------------------------------------------------------------------------- #
LENGTH_RE = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)\s*$")

UNIT_TO_MM = {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72.0,
              "pc": 25.4 / 6.0, "px": 25.4 / 96.0, "": 25.4 / 96.0}


def parse_length(value, default_unit="px"):
    """Return (number, unit) or (None, None)."""
    if value is None:
        return None, None
    m = LENGTH_RE.match(str(value))
    if not m:
        return None, None
    return float(m.group(1)), (m.group(2) or default_unit)


def length_to_mm(value, default_unit="px"):
    n, u = parse_length(value, default_unit)
    if n is None:
        return None
    return n * UNIT_TO_MM.get(u, UNIT_TO_MM["px"])


def format_mm(mm):
    if mm is None:
        return None
    return f"{mm:.4g}mm"


def fmt_num(x, digits=6):
    if x is None:
        return None
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.{digits}g}"


def local_name(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_style(s):
    out = {}
    if not s:
        return out
    for part in str(s).split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def style_str(d):
    return "; ".join(f"{k}: {v}" for k, v in d.items() if v is not None)


def set_style_prop(el, prop, value):
    st = parse_style(el.get("style", ""))
    st[prop] = value
    el.set("style", style_str(st))


def get_style_prop(el, prop, css=None):
    st = parse_style(el.get("style", ""))
    if prop in st:
        return st[prop]
    if el.get(prop) is not None:
        return el.get(prop)
    if css:
        return css.get(prop)
    return None


IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_mul(a, b):
    """Apply ``a`` first, then ``b`` (i.e. return b*a for column vectors)."""
    a0, a1, a2, a3, a4, a5 = a
    b0, b1, b2, b3, b4, b5 = b
    return (b0 * a0 + b2 * a1, b1 * a0 + b3 * a1,
            b0 * a2 + b2 * a3, b1 * a2 + b3 * a3,
            b0 * a4 + b2 * a5 + b4, b1 * a4 + b3 * a5 + b5)


def apply_mat(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def parse_transform(s):
    m = IDENTITY
    if not s:
        return m
    for name, args in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", s):
        nums = [float(x) for x in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", args)]
        t = IDENTITY
        if name == "translate" and nums:
            t = (1, 0, 0, 1, nums[0], nums[1] if len(nums) > 1 else 0.0)
        elif name == "scale" and nums:
            sx = nums[0]
            sy = nums[1] if len(nums) > 1 else sx
            t = (sx, 0, 0, sy, 0, 0)
        elif name == "rotate" and nums:
            a = math.radians(nums[0])
            c, s_ = math.cos(a), math.sin(a)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                t = mat_mul((1, 0, 0, 1, -cx, -cy), (c, s_, -s_, c, 0, 0))
                t = mat_mul(t, (1, 0, 0, 1, cx, cy))
            else:
                t = (c, s_, -s_, c, 0, 0)
        elif name == "matrix" and len(nums) >= 6:
            t = tuple(nums[:6])
        elif name == "skewX" and nums:
            t = (1, 0, math.tan(math.radians(nums[0])), 1, 0, 0)
        elif name == "skewY" and nums:
            t = (1, math.tan(math.radians(nums[0])), 0, 1, 0, 0)
        m = mat_mul(t, m)
    return m


PATH_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def path_points(d):
    """Approximate a path by its on-curve/control points (no arc expansion)."""
    if not d:
        return []
    toks = PATH_TOKEN.findall(str(d))
    pts = []
    i = 0
    cur = (0.0, 0.0)
    start = (0.0, 0.0)
    cmd = None
    while i < len(toks):
        t = toks[i]
        if re.match(r"^[A-Za-z]$", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                cur = start
                pts.append(cur)
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        c = cmd.upper()

        def take(n):
            nonlocal i
            vals = []
            for _ in range(n):
                if i < len(toks) and not re.match(r"^[A-Za-z]$", toks[i]):
                    vals.append(float(toks[i]))
                    i += 1
                else:
                    return None
            return vals

        try:
            if c == "M":
                v = take(2)
                if not v:
                    break
                x, y = v
                if rel:
                    x, y = cur[0] + x, cur[1] + y
                cur = (x, y)
                start = cur
                pts.append(cur)
                cmd = "l" if rel else "L"
            elif c == "L":
                v = take(2)
                if not v:
                    break
                x, y = (cur[0] + v[0], cur[1] + v[1]) if rel else v
                cur = (x, y)
                pts.append(cur)
            elif c == "H":
                v = take(1)
                if not v:
                    break
                x = cur[0] + v[0] if rel else v[0]
                cur = (x, cur[1])
                pts.append(cur)
            elif c == "V":
                v = take(1)
                if not v:
                    break
                y = cur[1] + v[0] if rel else v[0]
                cur = (cur[0], y)
                pts.append(cur)
            elif c in ("C", "S"):
                n = 6 if c == "C" else 4
                v = take(n)
                if not v:
                    break
                if c == "C":
                    p1 = (cur[0] + v[0], cur[1] + v[1]) if rel else (v[0], v[1])
                    p2 = (cur[0] + v[2], cur[1] + v[3]) if rel else (v[2], v[3])
                    p3 = (cur[0] + v[4], cur[1] + v[5]) if rel else (v[4], v[5])
                else:
                    p1 = cur
                    p2 = (cur[0] + v[0], cur[1] + v[1]) if rel else (v[0], v[1])
                    p3 = (cur[0] + v[2], cur[1] + v[3]) if rel else (v[2], v[3])
                pts.extend([p1, p2, p3])
                cur = p3
            elif c in ("Q", "T"):
                n = 4 if c == "Q" else 2
                v = take(n)
                if not v:
                    break
                if c == "Q":
                    p1 = (cur[0] + v[0], cur[1] + v[1]) if rel else (v[0], v[1])
                    p2 = (cur[0] + v[2], cur[1] + v[3]) if rel else (v[2], v[3])
                else:
                    p1 = cur
                    p2 = (cur[0] + v[0], cur[1] + v[1]) if rel else (v[0], v[1])
                pts.extend([p1, p2])
                cur = p2
            elif c == "A":
                v = take(7)
                if not v:
                    break
                p = (cur[0] + v[5], cur[1] + v[6]) if rel else (v[5], v[6])
                pts.append(p)
                cur = p
            else:
                i += 1
        except Exception:
            break
    return pts


def points_bbox(points):
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def bbox_intersects(a, b, pad=0.0):
    if a is None or b is None:
        return False
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def bbox_contains(outer, inner):
    if outer is None or inner is None:
        return False
    return (inner[0] >= outer[0] and inner[1] >= outer[1] and
            inner[2] <= outer[2] and inner[3] <= outer[3])


def bbox_overlap_area(a, b):
    if a is None or b is None:
        return 0.0
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def point_box_distance(pt, box):
    """Euclidean distance from a point to an axis-aligned box (0 when inside)."""
    if pt is None or box is None:
        return float("inf")
    dx = max(box[0] - pt[0], 0.0, pt[0] - box[2])
    dy = max(box[1] - pt[1], 0.0, pt[1] - box[3])
    return math.hypot(dx, dy)


def segment_intersects_box(a, b, box, pad=0.0):
    """True when segment a-b touches the padded axis-aligned box (Liang-Barsky)."""
    if box is None:
        return False
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            r = q / p
            if p < 0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def segment_cross_point(a, b, c, d, eps=1e-6):
    """Proper interior intersection point of segments a-b and c-d, else None."""
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    qx, qy = c[0] - a[0], c[1] - a[1]
    t = (qx * sy - qy * sx) / den
    u = (qx * ry - qy * rx) / den
    if eps < t < 1 - eps and eps < u < 1 - eps:
        return (a[0] + t * rx, a[1] + t * ry)
    return None


def png_sample_points(path, fracs):
    """Sample RGB values at fractional (fx, fy) positions; None without Pillow."""
    try:
        from PIL import Image  # type: ignore
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            out = []
            for fx, fy in fracs:
                x = max(0, min(w - 1, int(round(fx * (w - 1)))))
                y = max(0, min(h - 1, int(round(fy * (h - 1)))))
                out.append(rgb.getpixel((x, y)))
            return out
    except Exception:
        return None


def text_metrics(text, size, cjk_factor=1.0):
    """Estimate (width, height) in user units for a horizontal text run."""
    text = text or ""
    w = 0.0
    for ch in text:
        if ord(ch) > 0x2E7F:
            w += cjk_factor
        elif ch in "ilI.,:;'|!":
            w += 0.28
        elif ch in "MW@%":
            w += 0.9
        elif ch == " ":
            w += 0.3
        else:
            w += 0.56
    return w * size, size * 1.18


class SVGDocument:
    """A tolerant SVG reader with geometry, CSS and text helpers."""

    def __init__(self, path):
        self.path = str(path)
        self.raw = Path(path).read_text(encoding="utf-8", errors="replace")
        self.root = ET.fromstring(self.raw)
        self.parent = {c: p for p in self.root.iter() for c in p}
        self.css = self._parse_css()
        self._root_len = self._root_size()

    # -- basics ------------------------------------------------------------
    def _parse_css(self):
        rules = []
        for el in self.root.iter():
            if local_name(el.tag) != "style":
                continue
            txt = "".join(el.itertext())
            txt = re.sub(r"<!--|-->", "", txt)
            for sels, body in re.findall(r"([^{}]+)\{([^{}]*)\}", txt, flags=re.S):
                decls = parse_style(body)
                for sel in sels.split(","):
                    sel = sel.strip()
                    if sel:
                        rules.append((sel, decls))
        return rules

    def computed(self, el):
        props = {}
        # root inheritance for font
        for k in ("font-family", "font-size", "fill", "stroke"):
            if self.root.get(k):
                props[k] = self.root.get(k)
        classes = set((el.get("class") or "").split())
        eid = el.get("id")
        for sel, decls in self.css:
            ok = False
            if sel == "*":
                ok = True
            elif sel.startswith(".") and sel[1:] in classes:
                ok = True
            elif sel.startswith("#") and sel[1:] == eid:
                ok = True
            elif re.match(r"^[A-Za-z][\w-]*$", sel) and local_name(el.tag) == sel:
                ok = True
            elif re.match(r"^[A-Za-z][\w-]*\.[\w-]+$", sel):
                tag, cls = sel.split(".", 1)
                ok = local_name(el.tag) == tag and cls in classes
            if ok:
                props.update(decls)
        for k in ("font-family", "font-size", "fill", "stroke", "stroke-width",
                  "text-anchor", "font-weight", "font-style", "opacity"):
            if el.get(k) is not None:
                props[k] = el.get(k)
        props.update(parse_style(el.get("style", "")))
        return props

    def _root_size(self):
        w, wu = parse_length(self.root.get("width"))
        h, hu = parse_length(self.root.get("height"))
        vb = self.root.get("viewBox")
        if vb:
            try:
                vx, vy, vw, vh = [float(x) for x in re.split(r"[\s,]+", vb.strip())]
            except Exception:
                vx, vy, vw, vh = 0.0, 0.0, w or 100.0, h or 100.0
        else:
            vx, vy, vw, vh = 0.0, 0.0, w or 100.0, h or 100.0
        if w is None:
            w, wu = vw, "px"
        if h is None:
            h, hu = vh, "px"
        mm_w = w * UNIT_TO_MM.get(wu, UNIT_TO_MM["px"])
        mm_h = h * UNIT_TO_MM.get(hu, UNIT_TO_MM["px"])
        return {"width": w, "height": h, "unit_w": wu, "unit_h": hu,
                "viewbox": (vx, vy, vw, vh), "mm_w": mm_w, "mm_h": mm_h,
                "pt_per_unit": (mm_w * 72 / 25.4) / vw if vw else 1.0,
                "unit_per_pt": vw / (mm_w * 72 / 25.4) if mm_w else 1.0}

    @property
    def size(self):
        return self._root_len

    def set_physical_size(self, mm_w, mm_h):
        """Set root width/height in mm while keeping the current viewBox."""
        self.root.set("width", f"{mm_w:.4g}mm")
        self.root.set("height", f"{mm_h:.4g}mm")
        self._root_len = self._root_size()

    def set_viewbox(self, x, y, w, h):
        self.root.set("viewBox", f"{x:.6g} {y:.6g} {w:.6g} {h:.6g}")
        self._root_len = self._root_size()

    def iter(self, tag=None):
        for el in self.root.iter():
            if tag is None or local_name(el.tag) == tag:
                yield el

    def get_element_by_id(self, eid):
        for el in self.root.iter():
            if el.get("id") == eid:
                return el
        return None

    # -- geometry ----------------------------------------------------------
    def ctm(self, el):
        chain = []
        cur = el
        while cur is not None:
            chain.append(cur)
            cur = self.parent.get(cur)
        m = IDENTITY
        for node in reversed(chain):
            m = mat_mul(parse_transform(node.get("transform")), m)
        return m

    def local_bbox(self, el):
        tag = local_name(el.tag)
        def f(name, default=0.0):
            try:
                return float(el.get(name, default))
            except Exception:
                return default
        if tag == "rect":
            x, y, w, h = f("x"), f("y"), f("width"), f("height")
            return (x, y, x + w, y + h)
        if tag == "circle":
            cx, cy, r = f("cx"), f("cy"), f("r")
            return (cx - r, cy - r, cx + r, cy + r)
        if tag == "ellipse":
            cx, cy, rx, ry = f("cx"), f("cy"), f("rx"), f("ry")
            return (cx - rx, cy - ry, cx + rx, cy + ry)
        if tag == "line":
            x1, y1, x2, y2 = f("x1"), f("y1"), f("x2"), f("y2")
            return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if tag in ("polyline", "polygon"):
            nums = [float(v) for v in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", el.get("points", ""))]
            pts = list(zip(nums[0::2], nums[1::2]))
            return points_bbox(pts)
        if tag == "path":
            return points_bbox(path_points(el.get("d", "")))
        if tag == "image":
            x, y, w, h = f("x"), f("y"), f("width"), f("height")
            return (x, y, x + w, y + h)
        if tag == "text":
            x, y = f("x"), f("y")
            content = "".join(el.itertext())
            props = self.computed(el)
            size = self.font_size_user(el)
            anchor = (props.get("text-anchor") or "start").strip()
            w, h = text_metrics(content, size)
            if anchor == "middle":
                x -= w / 2
            elif anchor == "end":
                x -= w
            return (x, y - size * 0.8, x + w, y + size * 0.25)
        if tag == "use":
            x, y = f("x"), f("y")
            href = el.get("{http://www.w3.org/1999/xlink}href") or el.get("href")
            if href and href.startswith("#"):
                ref = self.get_element_by_id(href[1:])
                if ref is not None:
                    bb = self.local_bbox(ref)
                    if bb:
                        return (bb[0] + x, bb[1] + y, bb[2] + x, bb[3] + y)
            return None
        # group: union of children
        bb = None
        for c in list(el):
            bb = bbox_union(bb, self.local_bbox(c))
        return bb

    def bbox(self, el):
        """Absolute (user-unit) bbox including transforms."""
        tag = local_name(el.tag)
        if tag in ("g", "svg", "a", "switch"):
            bb = None
            for c in list(el):
                bb = bbox_union(bb, self.bbox(c))
            return bb
        bb = self.local_bbox(el)
        if bb is None:
            return None
        m = self.ctm(el)
        corners = [apply_mat(m, bb[0], bb[1]), apply_mat(m, bb[2], bb[1]),
                   apply_mat(m, bb[0], bb[3]), apply_mat(m, bb[2], bb[3])]
        return points_bbox(corners)

    def doc_bbox(self, exclude_background=True):
        vx, vy, vw, vh = self.size["viewbox"]
        canvas = (vx, vy, vx + vw, vy + vh)
        bb = None
        skip = {"defs", "style", "metadata", "title", "desc", "clipPath", "marker",
                "pattern", "linearGradient", "radialGradient", "g", "svg", "a", "switch"}
        for el in self.root.iter():
            tag = local_name(el.tag)
            if tag in skip:
                continue
            # skip a full-canvas background rect / path
            b = self.bbox(el)
            if b is None:
                continue
            if exclude_background and tag in ("rect", "path"):
                props = self.computed(el)
                if (b[0] <= canvas[0] + 1e-6 and b[1] <= canvas[1] + 1e-6 and
                        b[2] >= canvas[2] - 1e-6 and b[3] >= canvas[3] - 1e-6):
                    continue
            bb = bbox_union(bb, b)
        return bb

    # -- text --------------------------------------------------------------
    def font_size_user(self, el):
        props = self.computed(el)
        raw = props.get("font-size")
        if raw:
            n, u = parse_length(raw, "px")
            if n is not None:
                return n * (25.4 / 72.0 / UNIT_TO_MM["px"] if u == "pt" else 1.0)
        shorthand = props.get("font", "")
        m = re.search(r"([+-]?(?:\d+\.?\d*|\.\d+))\s*(px|pt|mm)?", str(shorthand))
        if m:
            n = float(m.group(1))
            u = m.group(2) or "px"
            return n * (25.4 / 72.0 / UNIT_TO_MM["px"] if u == "pt" else 1.0)
        return 10.0

    def font_family(self, el):
        props = self.computed(el)
        fam = props.get("font-family")
        if not fam:
            m = re.search(r"(?:\d+(?:\.\d+)?)(?:px|pt|mm)\s+([^;]+)", props.get("font", ""))
            if m:
                fam = m.group(1)
        return fam or ""

    def texts(self):
        out = []
        for el in self.iter("text"):
            content = "".join(el.itertext())
            if not content.strip():
                continue
            x, y = 0.0, 0.0
            try:
                x = float(el.get("x", 0))
                y = float(el.get("y", 0))
            except Exception:
                pass
            m = self.ctm(el)
            ax, ay = apply_mat(m, x, y)
            size_u = self.font_size_user(el)
            props = self.computed(el)
            anchor = (props.get("text-anchor") or "start").strip()
            bbox = self.bbox(el)
            out.append({
                "element": el, "id": el.get("id") or "", "text": content.strip(),
                "x": ax, "y": ay, "x_raw": x, "y_raw": y,
                "size_user": size_u,
                "size_pt": size_u * self.size["pt_per_unit"],
                "family": self.font_family(el),
                "anchor": anchor, "bbox": bbox,
                "fill": parse_color(props.get("fill"))[0],
                "style": props,
            })
        return out

    def set_text(self, el, text, keep_children=False):
        if not keep_children:
            for c in list(el):
                el.remove(c)
        el.text = text

    # -- serialisation -----------------------------------------------------
    def tostring(self):
        # preserve an XML declaration; ElementTree otherwise emits ns0 only if
        # a namespace was not registered (we registered the SVG one).
        body = ET.tostring(self.root, encoding="unicode")
        if not body.startswith("<?xml"):
            body = '<?xml version="1.0" encoding="UTF-8"?>\n' + body
        return body + ("\n" if not body.endswith("\n") else "")

    def save(self, path):
        write_text(path, self.tostring())
        return str(path)


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #
class RenderError(RuntimeError):
    pass


def _svg_physical_width_mm(svg_path):
    try:
        doc = SVGDocument(svg_path)
        return doc.size["mm_w"]
    except Exception:
        return None


def render_svg_to_png(svg_path, png_path, dpi=300, width_mm=None, background="white"):
    """Rasterise an SVG with a declared renderer chain.

    Renderer order: PyMuPDF -> cairosvg -> rsvg-convert -> inkscape.
    The PNG carries a real DPI tag, and its pixel width equals
    physical_width_mm/25.4*dpi (when the physical width is known).
    """
    svg_path = str(svg_path)
    png_path = str(png_path)
    Path(png_path).parent.mkdir(parents=True, exist_ok=True)
    phys_mm = width_mm or _svg_physical_width_mm(svg_path)
    errors = []
    # 1) PyMuPDF (new module name first, then the legacy alias)
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore
        doc = fitz.open(svg_path)
        page = doc[0]
        if phys_mm:
            target_px = phys_mm / 25.4 * dpi
            zoom = target_px / page.rect.width if page.rect.width else dpi / 72.0
        else:
            zoom = dpi / 72.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        raw = pix.tobytes("png")
        _save_png_with_dpi(raw, png_path, dpi)
        doc.close()
        return {"renderer": "PyMuPDF", "dpi": dpi, "width_mm": phys_mm,
                "width_px": pix.width, "height_px": pix.height}
    except Exception as exc:  # noqa: BLE001
        errors.append(f"PyMuPDF: {exc}")
    # 2) cairosvg
    try:
        import cairosvg  # type: ignore
        if phys_mm:
            out_w = int(round(phys_mm / 25.4 * dpi))
            cairosvg.svg2png(url=svg_path, write_to=png_path, output_width=out_w,
                             background_color=background)
        else:
            cairosvg.svg2png(url=svg_path, write_to=png_path, dpi=dpi,
                             background_color=background)
        _set_png_dpi(png_path, dpi)
        return {"renderer": "cairosvg", "dpi": dpi, "width_mm": phys_mm}
    except Exception as exc:  # noqa: BLE001
        errors.append(f"cairosvg: {exc}")
    # 3) rsvg-convert
    exe = shutil.which("rsvg-convert")
    if exe:
        try:
            w = str(int(round(phys_mm / 25.4 * dpi))) if phys_mm else None
            cmd = [exe, svg_path, "-o", png_path, "--dpi", str(dpi)]
            if w:
                cmd += ["-w", w]
            subprocess.run(cmd, check=True, capture_output=True)
            _set_png_dpi(png_path, dpi)
            return {"renderer": "rsvg-convert", "dpi": dpi, "width_mm": phys_mm}
        except Exception as exc:  # noqa: BLE001
            errors.append(f"rsvg-convert: {exc}")
    # 4) inkscape
    exe = shutil.which("inkscape")
    if exe:
        try:
            cmd = [exe, svg_path, "--export-type=png", f"--export-filename={png_path}",
                   f"--export-dpi={dpi}"]
            if phys_mm:
                cmd.append(f"--export-width={int(round(phys_mm / 25.4 * dpi))}")
            subprocess.run(cmd, check=True, capture_output=True)
            _set_png_dpi(png_path, dpi)
            return {"renderer": "inkscape", "dpi": dpi, "width_mm": phys_mm}
        except Exception as exc:  # noqa: BLE001
            errors.append(f"inkscape: {exc}")
    raise RenderError("no SVG renderer available; tried " + " | ".join(errors))


def _save_png_with_dpi(raw_png: bytes, png_path: str, dpi: int):
    try:
        from PIL import Image  # type: ignore
        im = Image.open(io.BytesIO(raw_png))
        im.load()
        im.save(png_path, "PNG", dpi=(dpi, dpi), optimize=False)
    except Exception:
        Path(png_path).write_bytes(raw_png)


def _set_png_dpi(png_path: str, dpi: int):
    try:
        from PIL import Image  # type: ignore
        im = Image.open(png_path)
        im.load()
        im.save(png_path, "PNG", dpi=(dpi, dpi))
    except Exception:
        pass


def png_info(path):
    """Return width, height, dpi, mode, has_alpha, nonwhite_fraction."""
    try:
        from PIL import Image  # type: ignore
        with Image.open(path) as im:
            info = {"width": im.width, "height": im.height, "mode": im.mode,
                    "format": im.format, "dpi": im.info.get("dpi")}
            info["has_alpha"] = im.mode in ("RGBA", "LA") or "transparency" in im.info
            rgb = im.convert("RGB")
            small = rgb.resize((min(200, im.width), min(200, im.height)))
            px = list(small.getdata())
            nonwhite = sum(1 for r, g, b in px if r < 245 or g < 245 or b < 245)
            info["nonwhite_fraction"] = nonwhite / max(1, len(px))
            return info
    except Exception as exc:
        return {"error": str(exc)}


def svg_to_pdf(svg_path, pdf_path):
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore
        doc = fitz.open(svg_path)
        pdf = doc.convert_to_pdf()
        Path(pdf_path).write_bytes(pdf)
        doc.close()
        return {"converter": "PyMuPDF", "bytes": len(pdf)}
    except Exception as exc:
        raise RenderError(f"SVG->PDF failed: {exc}")


# --------------------------------------------------------------------------- #
# fonts
# --------------------------------------------------------------------------- #
FONT_DIRS = [
    "/usr/share/fonts", "/usr/local/share/fonts", "~/.fonts", "~/.local/share/fonts",
    "/Library/Fonts", "/System/Library/Fonts", "~/Library/Fonts",
    r"C:\Windows\Fonts", os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts"),
]


def discover_fonts(max_files=4000):
    """Return [{path, family, subfamily, covers}] using fontTools when present."""
    records = []
    seen = 0
    for d in FONT_DIRS:
        d = os.path.expanduser(os.path.expandvars(d))
        if not os.path.isdir(d):
            continue
        for root, _dirs, files in os.walk(d):
            for fn in files:
                if not fn.lower().endswith((".ttf", ".otf", ".ttc")):
                    continue
                seen += 1
                if seen > max_files:
                    break
                path = os.path.join(root, fn)
                rec = {"path": path, "family": Path(fn).stem, "subfamily": "", "covers": None}
                try:
                    from fontTools.ttLib import TTFont, TTCollection  # type: ignore
                    fonts = []
                    if fn.lower().endswith(".ttc"):
                        coll = TTCollection(path, lazy=True)
                        fonts = coll.fonts[:2]
                    else:
                        fonts = [TTFont(path, lazy=True)]
                    for f in fonts[:1]:
                        names = f["name"].names if "name" in f else []
                        fam = None
                        for n in names:
                            if n.nameID == 1:
                                try:
                                    fam = n.toUnicode()
                                    break
                                except Exception:
                                    pass
                        rec["family"] = fam or rec["family"]
                        if "OS/2" in f and hasattr(f["OS/2"], "usWeightClass"):
                            rec["weight"] = f["OS/2"].usWeightClass
                        cmap = f.getBestCmap() if hasattr(f, "getBestCmap") else {}
                        rec["covers_path"] = path
                        rec["codepoints"] = set(cmap.keys()) if cmap else None
                except Exception:
                    pass
                records.append(rec)
            if seen > max_files:
                break
    # de-duplicate by family+path
    uniq = {}
    for r in records:
        uniq[(r["family"].lower(), r["path"])] = r
    return list(uniq.values())


def font_coverage(font_record, text):
    cps = font_record.get("codepoints")
    if cps is None:
        return None
    return all(ord(ch) in cps or ch in "\n\t " for ch in text)


def choose_font(text, requested=None, discovered=None, generic=("DejaVu Sans", "Arial")):
    """Pick an existing family that covers every character, or None.

    Returns (family, record, coverage_known, notes).
    """
    discovered = discovered if discovered is not None else discover_fonts()
    by_family = {}
    for r in discovered:
        by_family.setdefault(r["family"].lower(), []).append(r)
    wants = []
    if requested:
        if isinstance(requested, str):
            wants.extend([x.strip().strip("'\"") for x in requested.split(",")])
        elif isinstance(requested, (list, tuple)):
            wants.extend([str(x) for x in requested])
    wants.extend(generic)
    # exact family first
    for w in wants:
        recs = by_family.get(w.lower())
        if recs:
            for r in recs:
                cov = font_coverage(r, text)
                if cov is not False:
                    return r["family"], r, cov is True, "matched installed family"
    # any installed font that covers all characters
    for r in discovered:
        cov = font_coverage(r, text)
        if cov is True:
            return r["family"], r, True, "fallback installed font with full glyph coverage"
    # a CJK-capable family may be present even when requested was Latin-only
    for w in ("Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimHei",
              "PingFang SC", "WenQuanYi Zen Hei", "Arial Unicode MS"):
        recs = by_family.get(w.lower())
        if recs:
            return recs[0]["family"], recs[0], False, "CJK fallback family; coverage unverified"
    return (requested if isinstance(requested, str) and requested else None), None, False, \
        "no installed font covers all characters; declared fallback only"


# --------------------------------------------------------------------------- #
# result / contract plumbing
# --------------------------------------------------------------------------- #
def artifact_entry(path, kind, desc="", base=None):
    if not path or not os.path.isfile(path):
        return None
    entry = {"path": rel(path, base) if base else str(path).replace("\\", "/"),
             "kind": kind, "sha256": sha256(path), "bytes": os.path.getsize(path)}
    if desc:
        entry["description"] = desc
    return entry


def source_entry(path, kind=""):
    if not path or not os.path.isfile(path):
        return {"path": str(path).replace("\\", "/"), "sha256": None, "status": "missing"}
    return {"path": str(path).replace("\\", "/"), "sha256": sha256(path),
            "bytes": os.path.getsize(path), "kind": kind, "status": "ok"}


def contract_copy(case):
    for k in ("output_contract", "outputContract", "contract"):
        if isinstance(case, dict) and k in case:
            return copy.deepcopy(case[k])
    return None


def contract_compliance(contract, result):
    """Map contract keys to result keys; unknown keys become null + unmapped."""
    if contract is None:
        return {"present": False, "filled": [], "unmapped": [], "all_filled": True,
                "mapping": {}, "keys_seen": [], "notes": "no output_contract in case.json"}
    filled, unmapped, mapping = [], [], {}
    keys = []
    if isinstance(contract, dict):
        for k in contract.keys():
            if str(k) not in ("required_fields", "fields", "properties", "required"):
                keys.append(str(k))
        for sub in ("required_fields", "fields", "properties", "required"):
            v = contract.get(sub)
            if isinstance(v, list):
                keys.extend(str(x) for x in v)
            elif isinstance(v, dict):
                keys.extend(str(x) for x in v.keys())
    keys = list(dict.fromkeys(keys))
    arts = [a for a in (result.get("artifacts") or []) if isinstance(a, dict)]
    def artifact_for(key):
        nk = "".join(ch for ch in str(key).lower() if ch.isalnum())

        def by_ext(ext):
            return next((a for a in arts if str(a.get("path", "")).lower().endswith(ext)), None)

        def by_name(name):
            return next((a for a in arts if name in str(a.get("path", "")).lower()), None)

        extmap = (("svg", ".svg"), ("png", ".png"), ("image", ".png"), ("img", ".png"),
                  ("figure", ".svg"), ("diagram", ".svg"), ("pdf", ".pdf"),
                  ("tiff", ".tiff"), ("tif", ".tif"), ("eps", ".eps"),
                  ("csv", ".csv"))
        for token, ext in extmap:
            if token in nk:
                hit = by_ext(ext)
                if hit:
                    return str(hit["path"])
        tokens = ("preflight", "panel", "digitization", "stats", "issues",
                  "style_report", "style", "version", "change", "info",
                  "relations", "relation", "topology", "topolog", "ledger",
                  "layout", "check")
        for token in tokens:
            if token in nk:
                hit = next((a for a in arts if token.replace("_", "") in
                            str(a.get("path", "")).lower().replace("_", "")), None)
                if hit:
                    return str(hit["path"])
        # keyword families that do not literally appear in the artifact names
        if any(t in nk for t in ("note", "modif", "explain", "diff", "record", "change")):
            hit = by_name("change_list") or by_name("layout_check")
            if hit:
                return str(hit["path"])
        if any(t in nk for t in ("check", "ledger", "relation", "topolog")):
            hit = by_name("relations_check") or by_name("layout_check")
            if hit:
                return str(hit["path"])
        if "layout" in nk:
            hit = by_name("layout_check")
            if hit:
                return str(hit["path"])
        if any(t in nk for t in ("image", "img", "figure", "diagram", "output", "result")):
            hit = by_ext(".png") or by_ext(".svg")
            if hit:
                return str(hit["path"])
        return None
    for k in keys:
        if k in result and result.get(k) is not None:
            filled.append(k)
            mapping[k] = {"value": result.get(k), "source": "result"}
        elif k == "case_id" or k == "status":
            filled.append(k)
            mapping[k] = {"value": result.get(k), "source": "result"}
        else:
            hit = artifact_for(k)
            if hit:
                result[k] = hit
                filled.append(k)
                mapping[k] = {"value": hit, "source": "artifact"}
            else:
                result.setdefault(k, None)
                unmapped.append(k)
                mapping[k] = {"value": None, "source": "unmapped"}
    return {"present": True, "filled": filled, "unmapped": unmapped,
            "all_filled": not unmapped, "mapping": mapping, "keys_seen": keys}


def base_result(case, challenge_id, status="ok", summary=""):
    cid = case_id_of(case)
    return {
        "case_id": cid,
        "challenge_id": challenge_id,
        "skill_version": SKILL_VERSION,
        "status": status,
        "output_contract": contract_copy(case),
        "summary": summary,
        "artifacts": [],
        "evidence": [],
        "uncertainty": [],
        "missing": [],
        "sources": [],
        "change_records": [],
        "validation": {"ok": False, "errors": []},
    }


class Validation:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.checks = []

    def check(self, name, ok, detail="", severity="error"):
        self.checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            (self.errors if severity == "error" else self.warnings).append(f"{name}: {detail}")
        return bool(ok)

    def warn(self, name, ok, detail=""):
        return self.check(name, ok, detail, severity="warning")

    @property
    def ok(self):
        return not self.errors

    def as_dict(self):
        return {"ok": self.ok, "errors": self.errors, "warnings": self.warnings,
                "checks": self.checks}


def finalize(result, out_dir, validation: Validation, artifacts, summary=None):
    """Attach artifacts/contract compliance and write result.json atomically."""
    out_dir = Path(out_dir)
    clean = []
    for a in artifacts:
        if not a:
            continue
        a = dict(a)
        a["path"] = rel(a["path"], out_dir) if os.path.isabs(str(a["path"])) else str(a["path"])
        if "sha256" not in a and os.path.isfile(out_dir / a["path"]):
            a["sha256"] = sha256(out_dir / a["path"])
        clean.append(a)
    result["artifacts"] = clean
    if not result.get("evidence"):
        locator = ", ".join(str(a.get("path")) for a in clean) or "result.json"
        src = (result.get("sources") or [{}])[0].get("path") or ""
        result["evidence"] = [{"claim": result.get("summary") or "outputs produced",
                               "source": src, "locator": "artifacts: " + locator}]
    result["validation"] = validation.as_dict()
    result["contract_compliance"] = contract_compliance(result.get("output_contract"), result)
    if result.get("status") == "ok" and not validation.ok:
        result["status"] = "partial"
    if summary:
        result["summary"] = summary
    write_json(out_dir / "result.json", result)
    return result


# --------------------------------------------------------------------------- #
# small drawing helpers (used by rebuilders)
# --------------------------------------------------------------------------- #
def svg_header(width_mm, height_mm, viewbox=None, extra=""):
    vb = viewbox or f"0 0 {width_mm * 96 / 25.4:.4f} {height_mm * 96 / 25.4:.4f}"
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{width_mm:.4g}mm" height="{height_mm:.4g}mm" viewBox="{vb}" '
            f'version="1.1"{extra}>\n')


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def svg_text(x, y, text, size=8, family="Arial", anchor="start", fill="#222222",
             weight="normal", extra=""):
    return (f'<text x="{x:.3f}" y="{y:.3f}" font-family="{esc(family)}" '
            f'font-size="{size:.3f}" text-anchor="{anchor}" fill="{fill}" '
            f'font-weight="{weight}"{extra}>{esc(text)}</text>')


def marker_def(marker_id="arrowhead", color="#333333", size=8):
    return (f'<defs><marker id="{marker_id}" viewBox="0 0 10 10" refX="9" refY="5" '
            f'markerWidth="{size}" markerHeight="{size}" orient="auto-start-reverse">'
            f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{color}"/></marker></defs>')


def polyline_points(pts):
    return " ".join(f"{x:.3f},{y:.3f}" for x, y in pts)


def anchor_on_box(box, toward, pad=0.0):
    """Point on the rectangle boundary from box centre toward ``toward``."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    tx, ty = toward
    dx, dy = tx - cx, ty - cy
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return (cx, cy)
    hw, hh = (x1 - x0) / 2 + pad, (y1 - y0) / 2 + pad
    scale = min(hw / abs(dx) if abs(dx) > 1e-9 else float("inf"),
                hh / abs(dy) if abs(dy) > 1e-9 else float("inf"))
    return (cx + dx * scale, cy + dy * scale)


def route_orthogonal(p0, p1, obstacles=(), pad=6.0):
    """Simple orthogonal route that avoids axis-aligned obstacle boxes.

    Tries short L/Z routes first, then routes around the outside of the whole
    obstacle union on each of the four sides.
    """
    x0, y0 = p0
    x1, y1 = p1
    candidates = [
        [(x0, y0), (x1, y0), (x1, y1)],
        [(x0, y0), (x0, y1), (x1, y1)],
        [(x0, y0), (x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2), (x1, y1)],
        [(x0, y0), ((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1), (x1, y1)],
    ]
    valid = [ob for ob in obstacles if ob]
    if valid:
        ux0 = min(ob[0] for ob in valid)
        uy0 = min(ob[1] for ob in valid)
        ux1 = max(ob[2] for ob in valid)
        uy1 = max(ob[3] for ob in valid)
        gap = 24.0
        candidates += [
            [(x0, y0), (ux0 - gap, y0), (ux0 - gap, y1), (x1, y1)],
            [(x0, y0), (ux1 + gap, y0), (ux1 + gap, y1), (x1, y1)],
            [(x0, y0), (x0, uy0 - gap), (x1, uy0 - gap), (x1, y1)],
            [(x0, y0), (x0, uy1 + gap), (x1, uy1 + gap), (x1, y1)],
        ]
    best = None
    best_hits = 1e9
    for pts in candidates:
        hits = 0
        for a, b in zip(pts[:-1], pts[1:]):
            bb = (min(a[0], b[0]) - pad, min(a[1], b[1]) - pad,
                  max(a[0], b[0]) + pad, max(a[1], b[1]) + pad)
            hits += sum(1 for ob in valid if bbox_intersects(bb, ob))
        if hits < best_hits:
            best, best_hits = pts, hits
        if hits == 0:
            break
    return best


def element_selector(el):
    eid = el.get("id")
    if eid:
        return f"#{eid}"
    tag = local_name(el.tag)
    cls = el.get("class")
    return f"{tag}.{cls}" if cls else tag


def stable_id(el, prefix="el", counter=None):
    if el.get("id"):
        return el.get("id")
    if counter is not None:
        counter[0] += 1
        return f"{prefix}-{counter[0]:04d}"
    return prefix


def fmt_pct(x):
    return f"{x:.1f}%"


def ensure_dir(path):
    Path(path).mkdir(parents=True, exist_ok=True)
    return str(path)


def timestamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def md_table(rows, headers):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("\n", " ") for x in r) + " |")
    return "\n".join(out)


def find_plot_box(doc: SVGDocument):
    """Find the axes rectangle: clipPath rect, stroked rect, or axis-line bbox."""
    candidates = []
    # 1) clipPath rect (matplotlib and many vector editors)
    for cp in doc.iter("clipPath"):
        for el in cp.iter():
            if local_name(el.tag) == "rect":
                bb = doc.bbox(el)
                if bb and (bb[2] - bb[0]) > 20 and (bb[3] - bb[1]) > 20:
                    candidates.append((bb, "clipPath", el))
    # 2) stroked rect with no/small fill
    for el in doc.iter("rect"):
        props = doc.computed(el)
        stroke = parse_color(props.get("stroke"))[0]
        bb = doc.bbox(el)
        if not bb:
            continue
        if stroke and (bb[2] - bb[0]) > 20 and (bb[3] - bb[1]) > 20:
            candidates.append((bb, "stroked-rect", el))
    # 3) axis-aligned path frames (4-5 segments)
    for el in doc.iter("path"):
        props = doc.computed(el)
        if not parse_color(props.get("stroke"))[0]:
            continue
        d = el.get("d", "")
        bb = doc.bbox(el)
        if not bb:
            continue
        if re.search(r"[CcQqAa]", d):
            continue
        n = len(re.findall(r"[MLHVmlhv]", d))
        if 4 <= n <= 8 and (bb[2] - bb[0]) > 20 and (bb[3] - bb[1]) > 20:
            candidates.append((bb, "path-frame", el))
    if not candidates:
        return None
    vx, vy, vw, vh = doc.size["viewbox"]
    canvas_area = max(1.0, vw * vh)
    # prefer the largest candidate that is not the whole canvas
    filtered = [c for c in candidates
                if (c[0][2] - c[0][0]) * (c[0][3] - c[0][1]) < 0.98 * canvas_area]
    pool = filtered or candidates
    pool.sort(key=lambda c: (c[0][2] - c[0][0]) * (c[0][3] - c[0][1]), reverse=True)
    return {"bbox": pool[0][0], "source": pool[0][1], "element": pool[0][2]}


def axis_calibration(doc, plot_bbox, xlim, ylim=None, ylog=False):
    """Return px->value helpers.  y values use the SVG y-down convention."""
    x0, y0, x1, y1 = plot_bbox

    def x_of(v):
        return x0 + (float(v) - xlim[0]) / (xlim[1] - xlim[0]) * (x1 - x0)

    def value_of_x(px):
        return xlim[0] + (float(px) - x0) / (x1 - x0) * (xlim[1] - xlim[0])

    out = {"x_of": x_of, "value_of_x": value_of_x, "plot": plot_bbox}
    if ylim:
        if ylog and ylim[0] > 0 and ylim[1] > 0:
            l0, l1 = math.log10(ylim[0]), math.log10(ylim[1])

            def y_of(v):
                return y1 - (math.log10(float(v)) - l0) / (l1 - l0) * (y1 - y0)

            def value_of_y(py):
                return 10 ** (l0 + (y1 - float(py)) / (y1 - y0) * (l1 - l0))
        else:
            def y_of(v):
                return y1 - (float(v) - ylim[0]) / (ylim[1] - ylim[0]) * (y1 - y0)

            def value_of_y(py):
                return ylim[0] + (y1 - float(py)) / (y1 - y0) * (ylim[1] - ylim[0])
        out.update({"y_of": y_of, "value_of_y": value_of_y})
    return out


def collect_plot_frame_texts(doc):
    """Heuristic tick/axis text classification without assuming ids."""
    texts = doc.texts()
    frame = find_plot_box(doc)
    if not frame:
        return texts, None
    fb = frame["bbox"]
    for t in texts:
        bb = t["bbox"] or (t["x"], t["y"], t["x"], t["y"])
        cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
        t["inside_plot"] = bbox_contains(fb, bb)
        t["below_plot"] = cy > fb[3] and bb[0] >= fb[0] - 30 and bb[2] <= fb[2] + 30
        t["left_of_plot"] = cx < fb[0] and bb[1] >= fb[1] - 30 and bb[3] <= fb[3] + 30
        t["near_top"] = cy < fb[1]
        t["numeric"] = bool(re.match(r"^[−\-+]?\d+(?:\.\d+)?(?:\s*[x×]\s*10[−\-]?\d+)?$",
                                     t["text"].replace("°", "").strip()))
    return texts, frame


def stable_hash_subtree(el):
    """Canonical hash of an element subtree (attribute order normalised)."""
    def canon(e):
        attrs = tuple(sorted((local_name(k), v) for k, v in e.attrib.items()))
        children = tuple(canon(c) for c in list(e))
        return (local_name(e.tag), attrs, (e.text or "").strip(), children)
    payload = json.dumps(canon(el), ensure_ascii=False, sort_keys=True).encode("utf-8")
    return sha256_bytes(payload)


def attr_span(html: str, eid: str):
    """Find the start-tag span of an element with id=eid in raw SVG text."""
    pat = re.compile(r"<[A-Za-z][\w:.-]*(?:\s+[^<>]*?)?\sid\s*=\s*(['\"])" + re.escape(eid) + r"\1[^<>]*>")
    m = pat.search(html)
    if not m:
        return None
    return (m.start(), m.end())


def replace_or_insert_attr(tag_text: str, attr: str, value: str) -> str:
    """Replace an attribute in a single start tag, preserving everything else."""
    q = '"'
    val = str(value).replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    attr_pat = re.compile(r"(\s" + re.escape(attr) + r"\s*=\s*)(['\"])(.*?)\2", re.S)
    m = attr_pat.search(tag_text)
    if m:
        return tag_text[:m.start()] + m.group(1) + q + val + q + tag_text[m.end():]
    # insert before the closing > or />
    idx = tag_text.rfind("/>")
    if idx == -1:
        idx = tag_text.rfind(">")
    if idx == -1:
        return tag_text
    return tag_text[:idx] + f' {attr}={q}{val}{q}' + tag_text[idx:]


def inner_span(html: str, eid: str):
    """Return (start,end) of an element's inner text for simple text elements."""
    m = re.search(r"<text\b[^>]*\sid\s*=\s*(['\"])" + re.escape(eid) + r"\1[^>]*>", html)
    if not m:
        return None
    close = html.find("</text>", m.end())
    if close == -1:
        return None
    return (m.end(), close)
