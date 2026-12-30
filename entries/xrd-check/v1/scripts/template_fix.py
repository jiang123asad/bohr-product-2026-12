#!/usr/bin/env python3
"""Template-aware XRD two-panel figure self-check and repair.

This module implements the evaluation contract of S01 (xrd-60bd1981):

    python -X utf8 fix_figure.py <figure_package_dir> <output_dir>

It reads the exact template ids (curve-a{i}, curve-b{i}, sticks-{i}, card-{i},
name-{i}, plabel-{i}-{j}, legend-{i}, leghandle-{i}, xtick-a{k}, xtick-b{k},
xlabel-a/b, ylabel-a/b, panel-a/b), checks every element against data.json and
rewrites only the wrong attributes.  Curve geometry and correct card-stick
coordinates are never touched.  The output directory receives figure.svg,
figure.png (>=300 dpi, re-rendered from the repaired SVG), issues.json (a JSON
array of {element, problem, fix}) and result.json.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "xrd-60bd1981"
SKILL_VERSION = "1.1.0"

ID_RE = re.compile(
    r"^(?:curve-[ab]\d+|sticks-\d+|card-\d+|name-\d+|plabel-\d+-\d+|"
    r"legend-\d+|leghandle-\d+|xtick-[ab]\d+|xlabel-[ab]|ylabel-[ab]|panel-[ab])$"
)
PDF_RE = re.compile(r"(?:(?:PDF|ICDD|JCPDS)\s*#?\s*)?\d{2}-\d{3,4}-\d{4}|\b\d{2}-\d{4}\b", re.I)
FORMULA_RE = re.compile(r"(?<![A-Za-z0-9])((?:[A-Z][a-z]?\d*){2,})(?![A-Za-z0-9])")
NUM_TOKEN_RE = re.compile(r"[−\-+]?\d+(?:\.\d+)?")
SUB_FROM = "₀₁₂₃₄₅₆₇₈₉"
SUB_TO = "0123456789"
ASCII_TO_SUB = {str(i): ch for i, ch in enumerate(SUB_FROM)}


def to_ascii_sub(text: str) -> str:
    return "".join(SUB_TO[SUB_FROM.index(ch)] if ch in SUB_FROM else ch for ch in str(text))


def formula_sub_text(text: str) -> str:
    """Return display text with chemical-formula stoichiometric digits subscripted.

    PDF/ICDD card numbers are protected first so that their digits are never
    converted to subscripts.
    """
    text = to_ascii_sub(text)
    protected = []

    def _hide(m):
        protected.append(m.group(0))
        return f"\u0000{len(protected) - 1}\u0000"

    hidden = PDF_RE.sub(_hide, text)

    def _sub_formula(m):
        token = m.group(1)
        if not any(c.isdigit() for c in token):
            return token
        return "".join(ASCII_TO_SUB.get(c, c) for c in token)

    hidden = FORMULA_RE.sub(_sub_formula, hidden)
    for i, original in enumerate(protected):
        hidden = hidden.replace(f"\u0000{i}\u0000", original)
    return hidden


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def parse_number(text: str):
    if text is None:
        return None
    s = str(text).strip().replace("−", "-").replace("–", "-")
    m = NUM_TOKEN_RE.search(s)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def decimals_of(text: str) -> int:
    s = str(text).strip()
    m = re.search(r"(\d+)\.(\d+)", s)
    return len(m.group(2)) if m else 0


def fmt_like(value: float, decimals: int) -> str:
    if abs(value - round(value)) < 10 ** (-(decimals + 2)):
        value = round(value)
    return f"{value:.{decimals}f}"


def invert_mat(m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    if abs(det) < 1e-12:
        return fk.IDENTITY
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    ie = -(ia * e + ic * f)
    if_ = -(ib * e + id_ * f)
    return (ia, ib, ic, id_, ie, if_)


def is_template_package(pkg_dir) -> bool:
    pkg_dir = os.path.abspath(pkg_dir)
    if not os.path.isdir(pkg_dir):
        return False
    svgs = []
    direct = os.path.join(pkg_dir, "figure.svg")
    if os.path.isfile(direct):
        svgs.append(direct)
    else:
        for root, _dirs, files in os.walk(pkg_dir):
            for fn in files:
                if fn.lower().endswith(".svg"):
                    svgs.append(os.path.join(root, fn))
                    if len(svgs) >= 4:
                        break
            if len(svgs) >= 4:
                break
    pat = re.compile(r"""id\s*=\s*["'](?:panel-[ab]|curve-[ab]\d+|plabel-\d+-\d+|leghandle-\d+)["']""")
    for p in svgs[:4]:
        try:
            txt = Path(p).read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if pat.search(txt):
            return True
    return False


class Unit:
    def __init__(self, eid, el):
        self.id = eid
        self.el = el
        self.text_el = None
        self.texts = []
        self.paint_els = []
        tag0 = fk.local_name(el.tag)
        nodes = [el] + list(el.iter())
        if tag0 == "text":
            self.text_el = el
            self.texts = [el]
        for n in nodes:
            tag = fk.local_name(n.tag)
            if tag == "text" and n not in self.texts:
                self.texts.append(n)
                if self.text_el is None:
                    self.text_el = n
            if tag in ("path", "polyline", "line", "rect", "circle", "ellipse", "polygon"):
                if n not in self.paint_els:
                    self.paint_els.append(n)
        if self.text_el is None and self.texts:
            self.text_el = self.texts[0]


class TemplateFixer:
    def __init__(self, pkg_dir, out_dir):
        self.pkg_dir = os.path.abspath(pkg_dir)
        self.out_dir = os.path.abspath(out_dir)
        self.svg_path = self._find_file(("figure.svg", "xrd.svg"), ".svg")
        self.data_path = self._find_file(("data.json", "xrd_data.json"), ".json")
        self.png_path = self._find_file(("figure.png", "xrd.png"), ".png")
        self.data = fk.read_json(self.data_path, {}) if self.data_path else {}
        if not isinstance(self.data, dict):
            self.data = {}
        self.doc = fk.SVGDocument(self.svg_path)
        self.units = {}
        self.records = collections.OrderedDict()
        self.changes = []
        self.checks = {}
        self.uncertainty = []
        self.groups = collections.defaultdict(list)

    # ------------------------------------------------------------------ input
    def _find_file(self, names, ext):
        for n in names:
            p = os.path.join(self.pkg_dir, n)
            if os.path.isfile(p):
                return p
        try:
            hits = fk.list_files(self.pkg_dir, (ext,), recursive=True)
        except Exception:
            hits = []
        return hits[0] if hits else None

    def collect_units(self):
        for el in self.doc.root.iter():
            eid = el.get("id")
            if eid and ID_RE.match(eid):
                self.units[eid] = Unit(eid, el)
        for eid, u in self.units.items():
            m = re.match(r"^([a-z]+)-", eid)
            if m:
                self.groups[m.group(1)].append(eid)

    # ------------------------------------------------------------- style/util
    def eff_props(self, el):
        chain = []
        cur = el
        while cur is not None:
            chain.append(cur)
            cur = self.doc.parent.get(cur)
        props = {}
        for node in reversed(chain):
            c = self.doc.computed(node)
            for k, v in c.items():
                if v is not None:
                    props[k] = v
        return props

    def font_size_user(self, el):
        chain = []
        cur = el
        while cur is not None:
            chain.append(cur)
            cur = self.doc.parent.get(cur)
        size = 12.0
        for node in reversed(chain):
            props = self.doc.computed(node)
            raw = props.get("font-size")
            if raw:
                n, u = fk.parse_length(raw, "px")
                if n is None:
                    continue
                if u == "%":
                    size = size * n / 100.0
                elif u == "pt":
                    size = n * 25.4 / 72.0 / fk.UNIT_TO_MM["px"]
                elif u == "mm":
                    size = n / fk.UNIT_TO_MM["px"]
                elif u == "cm":
                    size = n * 10.0 / fk.UNIT_TO_MM["px"]
                elif u == "in":
                    size = n * 25.4 / fk.UNIT_TO_MM["px"]
                else:
                    size = n
        return size

    def font_size_pt(self, el):
        return self.font_size_user(el) * self.doc.size["pt_per_unit"]

    def paint_color(self, el, prop):
        props = self.eff_props(el)
        raw = props.get(prop)
        if prop == "fill":
            if raw is None:
                return "#000000"
            return fk.parse_color(raw)[0]
        if raw is None:
            return None
        return fk.parse_color(raw)[0]

    def set_paint(self, el, prop, value):
        el.set(prop, value)
        st = fk.parse_style(el.get("style", ""))
        if prop in st:
            st[prop] = value
            el.set("style", fk.style_str(st))

    def set_font_pt(self, el, pt):
        user = pt / self.doc.size["pt_per_unit"] if self.doc.size["pt_per_unit"] else pt
        val = fk.fmt_num(user, 5)
        el.set("font-size", val)
        st = fk.parse_style(el.get("style", ""))
        if "font-size" in st:
            st["font-size"] = val
            el.set("style", fk.style_str(st))

    def text_bbox(self, text_el, content=None):
        try:
            x = float(text_el.get("x", 0))
            y = float(text_el.get("y", 0))
        except Exception:
            x = y = 0.0
        props = self.eff_props(text_el)
        anchor = (props.get("text-anchor") or "start").strip()
        size = self.font_size_user(text_el)
        if content is None:
            content = "".join(text_el.itertext()).strip()
        w, h = fk.text_metrics(content, size)
        lx = x - w / 2.0 if anchor == "middle" else (x - w if anchor == "end" else x)
        local = (lx, y - 0.8 * size, lx + w, y + 0.25 * size)
        m = self.doc.ctm(text_el)
        corners = [fk.apply_mat(m, local[0], local[1]), fk.apply_mat(m, local[2], local[1]),
                   fk.apply_mat(m, local[0], local[3]), fk.apply_mat(m, local[2], local[3])]
        return fk.points_bbox(corners)

    def text_anchor_point(self, text_el):
        try:
            x = float(text_el.get("x", 0))
            y = float(text_el.get("y", 0))
        except Exception:
            x = y = 0.0
        return fk.apply_mat(self.doc.ctm(text_el), x, y)

    def set_global_xy(self, text_el, gx=None, gy=None):
        try:
            lx = float(text_el.get("x", 0))
            ly = float(text_el.get("y", 0))
        except Exception:
            lx = ly = 0.0
        cur_x, cur_y = fk.apply_mat(self.doc.ctm(text_el), lx, ly)
        tx = cur_x if gx is None else gx
        ty = cur_y if gy is None else gy
        inv = invert_mat(self.doc.ctm(text_el))
        nx, ny = fk.apply_mat(inv, tx, ty)
        text_el.set("x", fk.fmt_num(nx, 5))
        text_el.set("y", fk.fmt_num(ny, 5))

    def unit_bbox(self, unit):
        if unit.text_el is not None:
            return self.text_bbox(unit.text_el)
        return self.doc.bbox(unit.el)

    def point_list(self, el):
        tag = fk.local_name(el.tag)
        pts = []
        if tag == "polyline" or tag == "polygon":
            nums = [float(v) for v in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?",
                                                 el.get("points", ""))]
            pts = list(zip(nums[0::2], nums[1::2]))
        elif tag == "path":
            pts = fk.path_points(el.get("d", ""))
        if not pts:
            return []
        m = self.doc.ctm(el)
        return [fk.apply_mat(m, x, y) for x, y in pts]

    def unit_points(self, eid):
        u = self.units.get(eid)
        if not u:
            return []
        out = []
        for el in u.paint_els:
            if fk.local_name(el.tag) in ("path", "polyline", "polygon"):
                out.extend(self.point_list(el))
        return out

    # ------------------------------------------------------- text flattening
    def _tspan_sub_flag(self, el):
        st = fk.parse_style(el.get("style", ""))
        bs_raw = st.get("baseline-shift", el.get("baseline-shift"))
        bs = str(bs_raw or "").strip().lower()
        if bs:
            if bs in ("sub", "subscript") or bs.startswith("-"):
                return True
            if bs in ("super", "superscript") or bs.startswith("+"):
                return False
        dy = st.get("dy", el.get("dy"))
        if dy:
            nums = re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)", str(dy))
            if nums:
                try:
                    val = float(nums[0])
                except ValueError:
                    val = 0.0
                if val > 0.01:
                    return True
                if val < -0.01:
                    return False
        return None

    def flatten_text(self, text_el, content=None):
        """Return (ascii_text, sub_flags, raw_display_text, collapsed_pairs)."""
        out = []

        def walk(node, sub_in):
            tag = fk.local_name(node.tag)
            sub = sub_in
            if tag == "tspan":
                flag = self._tspan_sub_flag(node)
                if flag is not None:
                    sub = flag
            txt = node.text or ""
            for ch in txt:
                if ch in SUB_FROM:
                    out.append((SUB_TO[SUB_FROM.index(ch)], True))
                else:
                    out.append((ch, sub))
            for child in list(node):
                walk(child, sub)
                tail = child.tail or ""
                for ch in tail:
                    if ch in SUB_FROM:
                        out.append((SUB_TO[SUB_FROM.index(ch)], True))
                    else:
                        out.append((ch, sub))

        if content is not None:
            for ch in content:
                if ch in SUB_FROM:
                    out.append((SUB_TO[SUB_FROM.index(ch)], True))
                else:
                    out.append((ch, False))
        else:
            walk(text_el, False)
        while out and out[0][0].isspace():
            out.pop(0)
        while out and out[-1][0].isspace():
            out.pop()
        collapsed = []
        for ch, sub in out:
            if ch.isspace():
                if collapsed and collapsed[-1][0] == " ":
                    continue
                collapsed.append((" ", False))
            else:
                collapsed.append((ch, sub))
        ascii_text = "".join(c for c, _ in collapsed)
        flags = [s for _, s in collapsed]
        raw = "".join(c for c, _ in collapsed)
        return ascii_text, flags, raw, collapsed

    def canonical_expected(self, text, card=False):
        base = to_ascii_sub(text)
        base = collapse_ws(base)
        if card:
            display = formula_sub_text(base)
        else:
            display = formula_sub_text(base)
        ascii_expected = to_ascii_sub(display)
        flags = [ch in SUB_FROM for ch in display]
        return ascii_expected, flags, display

    def replace_text(self, text_el, display):
        for c in list(text_el):
            text_el.remove(c)
        text_el.text = display

    # -------------------------------------------------------- record helpers
    def add_issue(self, eid, problem, fix):
        rec = self.records.get(eid)
        if rec is None:
            rec = {"element": eid, "problems": [], "fixes": []}
            self.records[eid] = rec
        if problem and problem not in rec["problems"]:
            rec["problems"].append(problem)
        if fix and fix not in rec["fixes"]:
            rec["fixes"].append(fix)

    def log_change(self, eid, prop, before, after, reason):
        self.changes.append({"element": eid, "property": prop, "before": before,
                             "after": after, "reason": reason})

    # --------------------------------------------------------------- data prep
    def prepare_data(self):
        d = self.data
        self.column = d.get("column")
        width = d.get("width_cm")
        if width is None:
            width = 8.3 if self.column == "single" else (17.1 if self.column == "double" else None)
        self.width_cm = float(width) if width is not None else None
        self.xranges = {}
        panels = d.get("panels")
        if isinstance(panels, dict):
            for p in ("a", "b"):
                v = panels.get(p)
                if isinstance(v, dict):
                    xr = v.get("x_range") or v.get("xlim")
                    if isinstance(xr, (list, tuple)) and len(xr) >= 2:
                        self.xranges[p] = (float(xr[0]), float(xr[1]))
        raw_samples = d.get("samples")
        if not isinstance(raw_samples, list):
            raw_samples = d.get("series") if isinstance(d.get("series"), list) else []
        self.samples = []
        for i, s in enumerate(raw_samples, 1):
            if not isinstance(s, dict):
                continue
            name = s.get("name")
            name = str(name).strip() if name is not None else ""
            peaks = []
            rp = s.get("peaks")
            if isinstance(rp, list):
                for p in rp:
                    if isinstance(p, (int, float)):
                        peaks.append(float(p))
                    elif isinstance(p, dict):
                        v = p.get("x", p.get("two_theta", p.get("position")))
                        try:
                            peaks.append(float(v))
                        except (TypeError, ValueError):
                            pass
            card = s.get("card")
            card_name = None
            card_peaks = []
            if isinstance(card, str):
                card_name = card.strip()
            elif isinstance(card, dict):
                card_name = str(card.get("name") or card.get("label") or "").strip() or None
                ct = card.get("two_theta")
                if isinstance(ct, list):
                    for v in ct:
                        try:
                            card_peaks.append(float(v))
                        except (TypeError, ValueError):
                            pass
            self.samples.append({"i": i, "name": name, "peaks": sorted(peaks),
                                 "card_name": card_name, "card_peaks": sorted(card_peaks),
                                 "color": fk.parse_color(s.get("color") or s.get("colour"))[0],
                                 "raw": s})

    # ----------------------------------------------------------- panel mapping
    def find_frames(self):
        canvas = self.doc.size["viewbox"]
        cw, ch = canvas[2], canvas[3]
        frames = []
        for el in self.doc.root.iter():
            if fk.local_name(el.tag) != "rect":
                continue
            bb = self.doc.bbox(el)
            if not bb:
                continue
            w, h = bb[2] - bb[0], bb[3] - bb[1]
            if w < 0.15 * cw or h < 0.06 * ch:
                continue
            if w > 0.94 * cw and h > 0.94 * ch:
                continue
            props = self.eff_props(el)
            stroke = self.paint_color(el, "stroke")
            raw_fill = props.get("fill")
            fill = "#000000" if raw_fill is None else fk.parse_color(raw_fill)[0]
            if stroke is None:
                continue
            if fill not in (None, "#ffffff", "#fff"):
                continue
            frames.append(bb)
        return frames

    def calibrate(self):
        self.frames = self.find_frames()
        self.panel_box = {}
        self.curves = {"a": {}, "b": {}}
        for p in ("a", "b"):
            for s in self.samples:
                i = s["i"]
                eid = f"curve-{p}{i}"
                if eid in self.units:
                    pts = self.unit_points(eid)
                    if len(pts) >= 2:
                        self.curves[p][i] = pts
            all_pts = [pt for pts in self.curves[p].values() for pt in pts]
            if not all_pts:
                continue
            cb = fk.points_bbox(all_pts)
            chosen = None
            best = None
            sample_pts = all_pts if len(all_pts) <= 400 else all_pts[:: max(1, len(all_pts) // 400)]
            for fr in self.frames:
                inside = 0
                for px, py in sample_pts:
                    if fr[0] - 1 <= px <= fr[2] + 1 and fr[1] - 1 <= py <= fr[3] + 1:
                        inside += 1
                frac = inside / max(1, len(sample_pts))
                if frac > 0.05:
                    score = (frac, -(fr[2] - fr[0]) * (fr[3] - fr[1]))
                    if best is None or score > best:
                        best = score
                        chosen = fr
            if chosen is not None:
                box = (chosen[0], chosen[1], chosen[2], chosen[3])
            else:
                box = cb
            self.panel_box[p] = box
        self.x_of = {}
        self.value_of_x = {}
        for p in ("a", "b"):
            box = self.panel_box.get(p)
            xr = self.xranges.get(p)
            if not box or not xr or xr[1] == xr[0]:
                continue
            left, right = box[0], box[2]
            xmin, xmax = xr
            self.x_of[p] = lambda v, l=left, r=right, a=xmin, b=xmax: l + (v - a) / (b - a) * (r - l)
            self.value_of_x[p] = lambda x, l=left, r=right, a=xmin, b=xmax: a + (x - l) / (r - l) * (b - a)

    def curve_y_at(self, panel, sample_i, px, window=None):
        pts = self.curves.get(panel, {}).get(sample_i)
        if not pts:
            return None
        if window is None:
            window = max(1.0, 0.006 * (self.panel_box[panel][2] - self.panel_box[panel][0]))
        near = [p for p in pts if abs(p[0] - px) <= window]
        if near:
            return min(p[1] for p in near)
        # nearest point by x, with linear interpolation on bracketing points
        pts_sorted = sorted(pts, key=lambda q: q[0])
        if px <= pts_sorted[0][0]:
            return pts_sorted[0][1]
        if px >= pts_sorted[-1][0]:
            return pts_sorted[-1][1]
        for a, b in zip(pts_sorted, pts_sorted[1:]):
            if a[0] <= px <= b[0] and b[0] != a[0]:
                t = (px - a[0]) / (b[0] - a[0])
                return a[1] + t * (b[1] - a[1])
        return min(pts_sorted, key=lambda q: abs(q[0] - px))[1]

    # ---------------------------------------------------------- content checks
    def check_text_element(self, eid, expected_text, card=False, kind="name"):
        u = self.units.get(eid)
        if not u or u.text_el is None or expected_text is None:
            return
        current_ascii, current_flags, raw, _ = self.flatten_text(u.text_el)
        exp_ascii, exp_flags, display = self.canonical_expected(expected_text, card=card)
        if current_ascii != exp_ascii:
            before = raw
            self.replace_text(u.text_el, display)
            self.log_change(eid, "text", before, display, f"{kind} mismatch vs data.json")
            if kind == "name":
                self.add_issue(eid, f"样品名与 data.json 不一致（当前“{before}”，应为“{expected_text}”）",
                               f"按 data.json 将样品名修正为“{expected_text}”")
            elif kind == "legend":
                self.add_issue(eid, f"图例文字与 data.json 不一致（当前“{before}”，应为“{expected_text}”）",
                               f"按 data.json 将图例文字修正为“{expected_text}”")
            elif kind == "card":
                self.add_issue(eid, f"标准卡片名称/编号与 data.json 不一致（当前“{before}”，应为“{expected_text}”）",
                               f"按 data.json 将卡片名称修正为“{expected_text}”")
            elif kind == "panel":
                self.add_issue(eid, f"分图编号与模板不一致（当前“{before}”）", f"修正为“{expected_text}”")
            return
        # text content agrees; check chemical-formula subscripts / card-number non-subscripts
        if current_flags != exp_flags:
            before = raw
            missing_sub = any((not c) and e for c, e in zip(current_flags, exp_flags))
            bad_sub = any(c and (not e) for c, e in zip(current_flags, exp_flags))
            self.replace_text(u.text_el, display)
            self.log_change(eid, "subscript", before, display, "subscript convention")
            if card and bad_sub:
                self.add_issue(eid, "标准卡片号被设为下标（PDF#编号须为正常字号）",
                               "取消卡片号下标，仅化学式计量数保留下标")
            elif missing_sub:
                self.add_issue(eid, "化学式计量数未设为下标",
                               "将化学式计量数改为下标（如 Co₉S₈），卡片号保持正常字号")
            else:
                self.add_issue(eid, "上下标格式不符合规范",
                               "按化学式计量数下标、卡片号正常的规则修正")

    def check_names_and_legends(self):
        for s in self.samples:
            i = s["i"]
            if not s["name"]:
                continue
            self.check_text_element(f"name-{i}", s["name"], kind="name")
            self.check_text_element(f"legend-{i}", s["name"], kind="legend")
            self.check_name_position(i)

    def check_name_position(self, i):
        """Catch a grossly misplaced sample name in panel (a)."""
        eid = f"name-{i}"
        u = self.units.get(eid)
        box = self.panel_box.get("a")
        if not u or u.text_el is None or not box:
            return
        bb = self.unit_bbox(u)
        if not bb:
            return
        right = box[2]
        width = abs(box[2] - box[0])
        height = abs(box[3] - box[1])
        size = self.font_size_user(u.text_el)
        bad_x = bb[2] < right - 0.25 * width or bb[0] > right + 0.02 * width
        pts = self.curves.get("a", {}).get(i)
        y_end = None
        if pts:
            end_pts = sorted(pts, key=lambda p: p[0])[-max(3, len(pts) // 40):]
            y_end = min(p[1] for p in end_pts)
        bad_y = y_end is not None and bb[3] > y_end + 0.25 * size
        if not (bad_x or bad_y):
            return
        ax, ay = self.text_anchor_point(u.text_el)
        gx = right - max(4.0, 0.01 * width) if bad_x else None
        gy = (y_end - 0.85 * size) if (bad_y and y_end is not None) else None
        self.set_global_xy(u.text_el, gx=gx, gy=gy)
        if bad_x:
            st = u.text_el.get("text-anchor")
            if (st or "").strip() != "end":
                u.text_el.set("text-anchor", "end")
        self.log_change(eid, "xy", [round(ax, 2), round(ay, 2)],
                        [round(gx if gx is not None else ax, 2),
                         round(gy if gy is not None else ay, 2)], "sample name alignment")
        if bad_x:
            self.add_issue(eid, "样品名未位于 (a) 曲线右端上方（右对齐位置异常）",
                           "移回 (a) 曲线右端上方并保持右对齐")
        if bad_y:
            self.add_issue(eid, "样品名压在曲线/位于曲线下方",
                           "将样品名移到对应曲线右端上方")

    def check_cards(self):
        for s in self.samples:
            i = s["i"]
            if not s["card_name"]:
                continue
            self.check_text_element(f"card-{i}", s["card_name"], card=True, kind="card")

    def check_panels(self):
        for p in ("a", "b"):
            eid = f"panel-{p}"
            u = self.units.get(eid)
            if not u or u.text_el is None:
                continue
            cur = collapse_ws("".join(u.text_el.itertext()))
            expected = f"({p})"
            if to_ascii_sub(cur) != expected:
                before = cur
                self.replace_text(u.text_el, expected)
                self.log_change(eid, "text", before, expected, "panel label")
                self.add_issue(eid, f"分图编号与模板不一致（当前“{before}”，应为“{expected}”）",
                               f"将分图编号修正为“{expected}”")

    def check_axis_titles(self):
        # Axis-title text is only changed when data.json declares it, or when the
        # two panels disagree and one clearly matches the standard title pattern.
        for axis, default_pat in (("xlabel", ("2θ", "2theta")), ("ylabel", ("intensity",))):
            data_expected = self.data.get(axis) or self.data.get(axis + "_label")
            ids = [f"{axis}-a", f"{axis}-b"]
            units = [self.units.get(x) for x in ids]
            if any(u is None or u.text_el is None for u in units):
                continue
            texts = [collapse_ws("".join(u.text_el.itertext())) for u in units]
            if data_expected:
                exp = str(data_expected)
                for eid, u, cur in zip(ids, units, texts):
                    if cur != exp:
                        self.replace_text(u.text_el, exp)
                        self.log_change(eid, "text", cur, exp, "axis title from data.json")
                        self.add_issue(eid, f"坐标轴标题与 data.json 不一致（当前“{cur}”）",
                                       f"修正为“{exp}”")
                continue
            if texts[0] == texts[1]:
                continue

            def good(t):
                low = t.lower()
                if axis == "xlabel":
                    return ("2θ" in t or "2theta" in low) and ("degree" in low or "°" in t or "deg" in low)
                return "intensity" in low and ("a.u" in low or "arb" in low or "count" in low)

            g0, g1 = good(texts[0]), good(texts[1])
            if g0 != g1:
                idx = 1 if g0 else 0
                eid, u, cur = ids[idx], units[idx], texts[idx]
                target = texts[1 - idx]
                self.replace_text(u.text_el, target)
                self.log_change(eid, "text", cur, target, "axis title consistency")
                self.add_issue(eid, f"坐标轴标题“{cur}”与另一分图不一致（单位/标题异常）",
                               f"统一为“{target}”")

    # ------------------------------------------------------------ color check
    @staticmethod
    def _is_chromatic(color):
        rgb = fk.color_rgb(color)
        return bool(rgb) and (max(rgb) - min(rgb)) > 20

    def check_colors(self):
        # Legend text is black in most journal templates; only include it in
        # the colour-consistency group when the template itself uses coloured
        # legend text (at least one legend label is clearly chromatic).
        legend_coloured = False
        for s in self.samples:
            u = self.units.get(f"legend-{s['i']}")
            if u and u.text_el is not None:
                c = self.paint_color(u.text_el, "fill")
                if c and self._is_chromatic(c):
                    legend_coloured = True
        for s in self.samples:
            i = s["i"]
            items = []  # (eid, prop, element, color)
            specs = [(f"curve-a{i}", "stroke"), (f"curve-b{i}", "stroke"),
                     (f"name-{i}", "fill"), (f"card-{i}", "fill"),
                     (f"leghandle-{i}", "stroke")]
            if legend_coloured:
                specs.append((f"legend-{i}", "fill"))
            for eid, prop in specs:
                u = self.units.get(eid)
                if not u:
                    continue
                actual_prop = prop
                if prop == "fill":
                    if u.text_el is None:
                        continue
                    el = u.text_el
                else:
                    el = None
                    for cand in u.paint_els:
                        if fk.local_name(cand.tag) in ("line", "path", "polyline"):
                            el = cand
                            actual_prop = "stroke"
                            break
                    if el is None:
                        for cand in u.paint_els:
                            if fk.local_name(cand.tag) in ("rect", "circle", "ellipse"):
                                el = cand
                                actual_prop = "fill"
                                break
                    if el is None:
                        continue
                color = self.paint_color(el, actual_prop)
                if color is None:
                    continue
                items.append((eid, actual_prop, el, color))
            if len(items) < 2:
                continue
            counts = collections.Counter(c for _, _, _, c in items)
            declared_color = s.get("color")
            if declared_color:
                target = declared_color
                if all(c == target for _, _, _, c in items):
                    continue
            else:
                if len(counts) <= 1:
                    continue
                # majority, tie: prefer curve-a, then curve-b
                pref_order = [f"curve-a{i}", f"curve-b{i}", f"name-{i}", f"leghandle-{i}", f"card-{i}"]
                max_count = max(counts.values())
                tied = [c for c, n in counts.items() if n == max_count]
                if len(tied) == 1:
                    target = tied[0]
                else:
                    target = None
                    for pid in pref_order:
                        for eid, _prop, _el, c in items:
                            if eid == pid and c in tied:
                                target = c
                                break
                        if target:
                            break
                    target = target or tied[0]
            for eid, prop, el, color in items:
                if color == target:
                    continue
                if prop == "stroke":
                    uu = self.units.get(eid)
                    tgt_els = [c for c in (uu.paint_els if uu else []) if c is not None]
                    if not tgt_els:
                        tgt_els = [el]
                    for tel in tgt_els:
                        if fk.local_name(tel.tag) in ("line", "path", "polyline", "polygon"):
                            self.set_paint(tel, prop, target)
                else:
                    self.set_paint(el, prop, target)
                self.log_change(eid, prop, color, target, "sample color consistency")
                if prop == "fill":
                    self.add_issue(eid, f"颜色与同一样品其余元素不一致（当前 {color}，规范 {target}）",
                                   f"将文字颜色统一为样品的规范颜色 {target}")
                else:
                    self.add_issue(eid, f"颜色与同一样品其余元素不一致（当前 {color}，规范 {target}）",
                                   f"将线颜色统一为样品的规范颜色 {target}（曲线几何保持不变）")
                s["color"] = target

    # ------------------------------------------------------------- peaks check
    def choose_panel(self, points, default="a"):
        scores = {}
        for p, box in self.panel_box.items():
            n = 0
            for x, y in points:
                if box[0] - 2 <= x <= box[2] + 2 and box[1] - 2 <= y <= box[3] + 2:
                    n += 1
            scores[p] = n
        if not scores:
            return default
        best = max(scores.values())
        if best == 0:
            return default
        for p in (default, "a", "b"):
            if scores.get(p, -1) == best:
                return p
        return default

    def plabel_panel_for(self, i, labs):
        if not hasattr(self, "_plabel_panel"):
            self._plabel_panel = {}
        if i in self._plabel_panel:
            return self._plabel_panel[i]
        pts = []
        for _j, eid in labs:
            u = self.units.get(eid)
            if u and u.text_el is not None:
                pts.append(self.text_anchor_point(u.text_el))
        p = self.choose_panel(pts, default="a")
        self._plabel_panel[i] = p
        return p

    def check_peaks(self):
        for s in self.samples:
            i = s["i"]
            # labels belonging to sample i, sorted by j
            labs = []
            for eid in self.groups.get("plabel", []):
                m = re.match(rf"^plabel-{i}-(\d+)$", eid)
                if m:
                    labs.append((int(m.group(1)), eid))
            labs.sort()
            if not labs:
                continue
            panel = self.plabel_panel_for(i, labs)
            box = self.panel_box.get(panel)
            xof = self.x_of.get(panel)
            if not box or not xof:
                continue
            peaks = list(s["peaks"])
            if not peaks:
                continue
            peak_pairs = []
            if len(labs) == len(peaks):
                peak_pairs = list(zip(labs, peaks))
            else:
                # greedy nearest matching by label position / displayed value
                used = set()
                for j, eid in labs:
                    u = self.units[eid]
                    xcur = self.text_anchor_point(u.text_el)[0] if u and u.text_el is not None else None
                    txt = collapse_ws("".join(u.text_el.itertext())) if u and u.text_el is not None else ""
                    val = parse_number(txt)
                    best = None
                    for k, p in enumerate(peaks):
                        if k in used:
                            continue
                        dist = abs(xof(p) - xcur) if xcur is not None else abs((val if val is not None else 0) - p)
                        if best is None or dist < best[0]:
                            best = (dist, k)
                    if best is not None:
                        used.add(best[1])
                        peak_pairs.append(((j, eid), peaks[best[1]]))
            width = abs(box[2] - box[0])
            for (j, eid), peak in peak_pairs:
                u = self.units.get(eid)
                if not u or u.text_el is None:
                    continue
                txt = collapse_ws("".join(u.text_el.itertext()))
                val = parse_number(txt)
                expected_str = f"{peak:.1f}"
                if val is None or abs(val - peak) > 0.0501:
                    # preserve any unit suffix / degree symbol
                    suffix = ""
                    if txt.endswith("°"):
                        suffix = "°"
                    new_text = expected_str + suffix
                    before = txt
                    self.replace_text(u.text_el, new_text)
                    self.log_change(eid, "text", before, new_text, "peak value vs data.json")
                    self.add_issue(eid, f"峰位标注数值与 data.json 不一致（当前“{before}”，应为 {expected_str}）",
                                   f"按 data.json 将该峰位标注修正为 {new_text}")
                px = xof(peak)
                ax, ay = self.text_anchor_point(u.text_el)
                tol_x = max(1.5, 0.008 * width)
                if abs(ax - px) > tol_x:
                    old = ax
                    self.set_global_xy(u.text_el, gx=px)
                    self.log_change(eid, "x", fk.fmt_num(old, 4), fk.fmt_num(px, 4),
                                    "peak label x vs calibrated peak")
                    self.add_issue(eid, f"峰位标签未位于对应峰顶正上方（横向偏差 {abs(ax - px):.1f} 用户单位）",
                                   f"按 ({panel}) 轴标定将标签移动到 {peak:.1f}° 峰顶正上方")
                # vertical position: label should stay above the peak top
                cy_peak = self.curve_y_at(panel, i, px)
                bb = self.text_bbox(u.text_el)
                size = self.font_size_user(u.text_el)
                if cy_peak is not None and bb is not None and bb[3] > cy_peak + 0.25 * size:
                    new_y = cy_peak - 0.85 * size
                    old_y = self.text_anchor_point(u.text_el)[1]
                    self.set_global_xy(u.text_el, gy=new_y)
                    self.log_change(eid, "y", fk.fmt_num(old_y, 4), fk.fmt_num(new_y, 4),
                                    "peak label below peak top")
                    self.add_issue(eid, "峰位标签未位于对应峰顶正上方（压到峰顶/曲线）",
                                   "将标签移回该峰顶正上方")

    # ------------------------------------------------------------- sticks check
    def check_sticks(self):
        tol = 1.5
        for s in self.samples:
            i = s["i"]
            u = self.units.get(f"sticks-{i}")
            if not u or not s["card_peaks"]:
                continue
            lines = [el for el in u.paint_els
                     if fk.local_name(el.tag) in ("line", "path", "rect", "polyline")]
            if not lines:
                continue
            cur = []
            centres = []
            for el in lines:
                bb = self.doc.bbox(el)
                if not bb:
                    continue
                cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
                cur.append((cx, el))
                centres.append((cx, cy))
            cur.sort(key=lambda t: t[0])
            panel = self.choose_panel(centres, default="b")
            box = self.panel_box.get(panel)
            xof = self.x_of.get(panel)
            xr = self.xranges.get(panel)
            if not box or not xof or not xr:
                continue
            width = abs(box[2] - box[0])
            tol = max(1.2, 0.004 * width)
            expected_vals = [v for v in s["card_peaks"] if xr[0] - 0.02 <= v <= xr[1] + 0.02]
            expected_vals.sort()
            if len(cur) != len(expected_vals):
                # card peaks outside the zoom panel may or may not be drawn;
                # without an exact one-to-one mapping only flag clear outliers
                # when every current stick has a nearby expected value.
                exp_x = [xof(v) for v in expected_vals]
                if not exp_x:
                    continue
                unmatched = []
                for cx, _el in cur:
                    d = min(abs(cx - ex) for ex in exp_x)
                    if d > tol:
                        unmatched.append((cx, d))
                if not unmatched:
                    continue
                # cannot safely add/delete sticks; record only if the count agrees
                # after dropping expected lines outside the drawn x span
                span = (cur[0][0], cur[-1][0])
                exp_in = [ex for ex in exp_x if span[0] - tol <= ex <= span[1] + tol]
                if len(exp_in) != len(cur):
                    continue
                exp_x = exp_in
            else:
                exp_x = [xof(v) for v in expected_vals]
            moved = []
            for (cx, el), ex in zip(cur, exp_x):
                if abs(cx - ex) > tol:
                    moved.append((cx, ex, el))
            if not moved:
                continue
            for cx, ex, el in moved:
                tag = fk.local_name(el.tag)
                dx = ex - cx
                if tag == "line":
                    try:
                        x1 = float(el.get("x1", cx))
                        x2 = float(el.get("x2", cx))
                    except Exception:
                        x1 = x2 = cx
                    # account for transform: use delta in global coordinate for
                    # the common no-transform case; otherwise set directly.
                    m = self.doc.ctm(el)
                    if abs(m[0] - 1) < 1e-6 and abs(m[1]) < 1e-6 and abs(m[2]) < 1e-6 and abs(m[3] - 1) < 1e-6:
                        el.set("x1", fk.fmt_num(x1 + dx, 5))
                        el.set("x2", fk.fmt_num(x2 + dx, 5))
                    else:
                        gx1 = fk.apply_mat(m, x1, 0)[0]
                        gx2 = fk.apply_mat(m, x2, 0)[0]
                        inv = invert_mat(m)
                        nx1 = fk.apply_mat(inv, gx1 + dx, 0)[0]
                        nx2 = fk.apply_mat(inv, gx2 + dx, 0)[0]
                        el.set("x1", fk.fmt_num(nx1, 5))
                        el.set("x2", fk.fmt_num(nx2, 5))
                elif tag == "rect":
                    try:
                        x0 = float(el.get("x", 0))
                    except Exception:
                        x0 = 0.0
                    m = self.doc.ctm(el)
                    if abs(m[0] - 1) < 1e-6 and abs(m[1]) < 1e-6 and abs(m[2]) < 1e-6 and abs(m[3] - 1) < 1e-6:
                        el.set("x", fk.fmt_num(x0 + dx, 5))
                    else:
                        inv = invert_mat(m)
                        nx = fk.apply_mat(inv, cx + dx, 0)[0]
                        el.set("x", fk.fmt_num(nx, 5))
                elif tag == "path":
                    # keep path data untouched; translate the thin vertical stroke
                    old_tr = (el.get("transform") or "").strip()
                    el.set("transform", (old_tr + " " if old_tr else "") +
                           f"translate({fk.fmt_num(dx, 5)} 0)")
            self.add_issue(f"sticks-{i}",
                           f"参考卡片竖线位置与 data.json 中 card.two_theta 不一致（{len(moved)} 根竖线偏移）",
                           f"按 card.two_theta 与 ({panel}) 轴标定重新对齐竖线横坐标（保持竖线高度、颜色与数量）")
            self.log_change(f"sticks-{i}", "x", [round(c, 3) for c, _ in cur],
                            [round(ex, 3) for ex in exp_x], "card stick x vs card.two_theta")

    # --------------------------------------------------------------- tick check
    def _tick_entries(self, panel):
        out = []
        for eid in self.groups.get("xtick", []):
            m = re.match(rf"^xtick-{panel}(\d+)$", eid)
            if not m:
                continue
            u = self.units.get(eid)
            if not u or u.text_el is None:
                continue
            txt = collapse_ws("".join(u.text_el.itertext()))
            val = parse_number(txt)
            ax, _ay = self.text_anchor_point(u.text_el)
            out.append({"k": int(m.group(1)), "id": eid, "unit": u, "text": txt,
                        "val": val, "x": ax})
        out.sort(key=lambda d: d["k"])
        return out

    def check_ticks(self):
        for p in ("a", "b"):
            box = self.panel_box.get(p)
            xof = self.x_of.get(p)
            vof = self.value_of_x.get(p)
            xr = self.xranges.get(p)
            if not box or not xof or not vof or not xr:
                continue
            ticks = self._tick_entries(p)
            if not ticks:
                continue
            tol_val = max(0.02, 0.003 * (xr[1] - xr[0]))
            width = abs(box[2] - box[0])
            tol_px = max(1.5, 0.006 * width)
            # decimal convention from the panel's tick texts
            decs = [decimals_of(t["text"]) for t in ticks]
            dec_mode = max(set(decs), key=decs.count) if decs else 0
            implied = [vof(t["x"]) for t in ticks]
            mismatch = [t for t, imp in zip(ticks, implied)
                        if t["val"] is None or abs(t["val"] - imp) > tol_val]
            if not mismatch:
                continue
            actual_vals = [t["val"] for t in ticks]
            actual_ok = all(v is not None for v in actual_vals)
            uniform_actual = False
            uniform_implied = False
            if len(ticks) >= 3:
                gaps_a = [b - a for a, b in zip(actual_vals, actual_vals[1:])] if actual_ok else []
                gaps_i = [b - a for a, b in zip(implied, implied[1:])]
                if gaps_a:
                    med = sorted(gaps_a)[len(gaps_a) // 2]
                    uniform_actual = all(abs(g - med) <= max(tol_val * 1.5, abs(med) * 0.01) for g in gaps_a) and abs(med) > 0
                medi = sorted(gaps_i)[len(gaps_i) // 2]
                uniform_implied = all(abs(g - medi) <= max(tol_val * 1.5, abs(medi) * 0.01) for g in gaps_i) and abs(medi) > 0
            if actual_ok and uniform_actual and not uniform_implied:
                # tick text values are on a regular grid; one or more tick
                # elements were moved horizontally -> restore x from the value.
                for t, imp in zip(ticks, implied):
                    ex = xof(t["val"])
                    if abs(t["x"] - ex) > tol_px:
                        self.set_global_xy(t["unit"].text_el, gx=ex)
                        self.log_change(t["id"], "x", fk.fmt_num(t["x"], 4), fk.fmt_num(ex, 4),
                                        "tick x vs tick value")
                        self.add_issue(t["id"], f"横轴刻度位置与刻度值/曲线位置不一致（当前位于 {imp:.2f}）",
                                       f"按 {p} 轴标定将刻度移动到 {t['text']}")
                continue
            # default: tick positions are right; correct the displayed value
            consistent = [t for t, imp in zip(ticks, implied)
                          if t["val"] is not None and abs(t["val"] - imp) <= tol_val]
            nonint_decs = [decimals_of(t["text"]) for t in consistent
                           if abs(t["val"] - round(t["val"])) > 1e-6]
            int_txts = [t["text"] for t in consistent
                        if abs(t["val"] - round(t["val"])) <= 1e-6]
            if nonint_decs:
                dec_nonint = max(set(nonint_decs), key=nonint_decs.count)
            else:
                dec_nonint = 1
            dec_int = 0
            if int_txts and any("." in s for s in int_txts):
                dec_int = max(decimals_of(s) for s in int_txts)
            for t, imp in zip(ticks, implied):
                if t["val"] is not None and abs(t["val"] - imp) <= tol_val:
                    continue
                if abs(imp - round(imp)) <= 1e-4:
                    d = dec_int
                else:
                    d = dec_nonint
                new_text = fmt_like(imp, d)
                before = t["text"]
                self.replace_text(t["unit"].text_el, new_text)
                self.log_change(t["id"], "text", before, new_text, "tick label vs calibrated position")
                self.add_issue(t["id"],
                               f"横轴刻度数字与曲线位置不一致（当前位置对应 {new_text}，图中写“{before}”）",
                               f"按 {p} 轴标定将刻度数字修正为 {new_text}")

    # ------------------------------------------------------------- font check
    def raw_font_info(self, el):
        """Return (numeric_value, unit) exactly as declared/inherited (no viewBox scaling)."""
        props = self.eff_props(el)
        raw = props.get("font-size")
        if not raw and props.get("font"):
            m = re.search(r"([+-]?(?:\d+\.?\d*|\.\d+))\s*(px|pt|mm)?", str(props.get("font")))
            if m:
                return float(m.group(1)), (m.group(2) or "")
        if not raw:
            return None, None
        n, u = fk.parse_length(raw, "px")
        return n, u

    def set_font_value(self, el, target, unit=""):
        val = f"{target:.4g}"
        if unit == "pt":
            val += "pt"
        el.set("font-size", val)
        st = fk.parse_style(el.get("style", ""))
        if "font-size" in st:
            st["font-size"] = val
            el.set("style", fk.style_str(st))

    def check_fonts(self):
        text_units = [(eid, u) for eid, u in self.units.items() if u.text_el is not None]
        if not text_units:
            return
        phys = {}
        rawv = {}
        for eid, u in text_units:
            phys[eid] = self.font_size_pt(u.text_el)
            n, _unit = self.raw_font_info(u.text_el)
            rawv[eid] = n if (n is not None and _unit not in ("%", "em", "rem")) else None

        def in_range(v):
            return v is not None and 5.95 <= v <= 8.05

        raw_in = sum(1 for v in rawv.values() if in_range(v))
        phys_in = sum(1 for v in phys.values() if in_range(v))
        raw_mode = (raw_in > 0.6 * len(text_units) and phys_in < 0.6 * len(text_units))
        for eid, u in text_units:
            if raw_mode:
                size_val = rawv.get(eid)
                if size_val is None:
                    size_val = phys[eid]
                    mode = "physical"
                else:
                    mode = "raw"
            else:
                size_val = phys[eid]
                mode = "physical"
            if 5.95 <= size_val <= 8.05:
                continue
            target = 6.0 if size_val < 5.95 else 8.0
            if mode == "raw":
                _n, unit = self.raw_font_info(u.text_el)
                self.set_font_value(u.text_el, target, unit if unit == "pt" else "")
            else:
                self.set_font_pt(u.text_el, target)
            self.log_change(eid, "font-size", f"{size_val:.2f}pt", f"{target:.2f}pt",
                            "journal font size 6-8 pt")
            if size_val < 5.95:
                self.add_issue(eid, f"字号 {size_val:.1f} pt 小于 6 pt 下限",
                               f"将字号调整为 {target:.0f} pt（落在 6–8 pt 范围内）")
            else:
                self.add_issue(eid, f"字号 {size_val:.1f} pt 超出 8 pt 上限",
                               f"将字号调整为 {target:.0f} pt（落在 6–8 pt 范围内）")

    # --------------------------------------------------------- geometry checks
    def role_expected(self, eid):
        """Return (expected_x_global_or_None, expected_y_baseline_or_None)."""
        m = re.match(r"^plabel-(\d+)-(\d+)$", eid)
        if m:
            i, j = int(m.group(1)), int(m.group(2))
            s = next((x for x in self.samples if x["i"] == i), None)
            panel = getattr(self, "_plabel_panel", {}).get(i, "a")
            box = self.panel_box.get(panel)
            if s and box and self.x_of.get(panel):
                labs = sorted(int(mm.group(1)) for eid2 in self.groups.get("plabel", [])
                              if (mm := re.match(rf"^plabel-{i}-(\d+)$", eid2)))
                if 1 <= j - 1 < len(s["peaks"]) and len(labs) == len(s["peaks"]):
                    peak = s["peaks"][j - 1]
                    px = self.x_of[panel](peak)
                    py = self.curve_y_at(panel, i, px)
                    u = self.units.get(eid)
                    size = self.font_size_user(u.text_el) if u and u.text_el is not None else 10.0
                    return px, (py - 0.85 * size if py is not None else None)
        m = re.match(r"^name-(\d+)$", eid)
        if m:
            i = int(m.group(1))
            box = self.panel_box.get("a")
            if box:
                width = abs(box[2] - box[0])
                pts = self.curves.get("a", {}).get(i)
                if pts:
                    end_pts = sorted(pts, key=lambda p: p[0])[-max(3, len(pts) // 40):]
                    y_end = min(p[1] for p in end_pts)
                else:
                    y_end = None
                u = self.units.get(eid)
                size = self.font_size_user(u.text_el) if u and u.text_el is not None else 10.0
                ex = box[2] - max(4.0, 0.01 * width)
                ey = (y_end - 0.85 * size) if y_end is not None else None
                return ex, ey
        return None, None

    def check_outside_and_overlap(self):
        canvas = self.doc.size["viewbox"]
        x0, y0 = canvas[0], canvas[1]
        x1, y1 = canvas[0] + canvas[2], canvas[1] + canvas[3]
        tol = max(0.5, 0.001 * min(canvas[2], canvas[3]))
        text_ids = [eid for eid, u in self.units.items() if u.text_el is not None]
        boxes = {}
        for eid in text_ids:
            u = self.units[eid]
            bb = self.unit_bbox(u)
            if bb:
                boxes[eid] = bb
        # 1) outside canvas
        for eid, bb in boxes.items():
            if eid in self.records:
                # still clamp if it were outside, but an already-recorded
                # element is normally already fixed
                pass
            over_l = x0 + tol - bb[0]
            over_r = bb[2] - (x1 - tol)
            over_t = y0 + tol - bb[1]
            over_b = bb[3] - (y1 - tol)
            dx = dy = 0.0
            if over_l > 0 and over_l >= over_r:
                dx = over_l
            elif over_r > 0:
                dx = -over_r
            if over_t > 0 and over_t >= over_b:
                dy = over_t
            elif over_b > 0:
                dy = -over_b
            if dx or dy:
                u = self.units[eid]
                ax, ay = self.text_anchor_point(u.text_el)
                self.set_global_xy(u.text_el, gx=ax + dx, gy=ay + dy)
                self.log_change(eid, "xy", [round(ax, 2), round(ay, 2)],
                                [round(ax + dx, 2), round(ay + dy, 2)], "text outside canvas")
                self.add_issue(eid, "文字超出画布边界",
                               "平移回画布内并保留原文字内容与字号")
        # refresh boxes after outside fixes
        boxes = {}
        for eid in text_ids:
            bb = self.unit_bbox(self.units[eid])
            if bb:
                boxes[eid] = bb
        # 2) text overlapping text (in-plot labels only; axis ticks/titles are
        #    laid out next to lines by design and excluded from pairs)
        in_plot = [eid for eid in text_ids
                   if re.match(r"^(plabel|name|legend|card)-", eid) and eid in boxes]
        for a_idx in range(len(in_plot)):
            for b_idx in range(a_idx + 1, len(in_plot)):
                ea, eb = in_plot[a_idx], in_plot[b_idx]
                ba, bb = boxes[ea], boxes[eb]
                ow = min(ba[2], bb[2]) - max(ba[0], bb[0])
                oh = min(ba[3], bb[3]) - max(ba[1], bb[1])
                wa, ha = ba[2] - ba[0], ba[3] - ba[1]
                wb, hb = bb[2] - bb[0], bb[3] - bb[1]
                if ow <= 0 or oh <= 0:
                    continue
                if ow < 0.30 * min(wa, wb) or oh < 0.30 * min(ha, hb):
                    continue
                if (ow * oh) < 0.35 * min(wa * ha, wb * hb):
                    continue
                culprit = self._overlap_culprit(ea, eb)
                if culprit is None:
                    continue
                other = eb if culprit == ea else ea
                self._fix_overlap(culprit, other)
                self.add_issue(culprit, f"文字与 {other} 重叠",
                               f"移开至不重叠的规范位置（保持文字内容与字号）")
        # 3) text crossing curves / plot frame (strong penetration only)
        self._check_text_crossings()

    def _role_dev(self, eid):
        u = self.units.get(eid)
        if not u or u.text_el is None:
            return 0.0
        score = 0.0
        ex, ey = self.role_expected(eid)
        ax, ay = self.text_anchor_point(u.text_el)
        if ex is not None:
            box = self.panel_box.get("a")
            width = abs(box[2] - box[0]) if box else 1.0
            score += abs(ax - ex) / max(1.0, width)
        if ey is not None:
            box = self.panel_box.get("a")
            height = abs(box[3] - box[1]) if box else 1.0
            score += abs(ay - ey) / max(1.0, height)
        m = re.match(r"^legend-(\d+)$", eid)
        if m:
            i = m.group(1)
            h = self.units.get(f"leghandle-{i}")
            if h and h.paint_els:
                hb = self.doc.bbox(h.paint_els[0])
                tb = self.unit_bbox(u)
                if hb and tb:
                    score += abs((hb[1] + hb[3]) / 2 - (tb[1] + tb[3]) / 2) / max(1.0, tb[3] - tb[1] + 1e-6) * 0.25
        return score

    def _overlap_culprit(self, ea, eb):
        da, db = self._role_dev(ea), self._role_dev(eb)
        anchored_a = ea.startswith(("plabel-", "name-"))
        anchored_b = eb.startswith(("plabel-", "name-"))
        if da > 0.02 and db <= 0.02:
            return ea
        if db > 0.02 and da <= 0.02:
            return eb
        if da > 0.02 and db > 0.02:
            return ea if da >= db else eb
        # neither is clearly displaced from a data anchor: if exactly one is a
        # free legend/card text, treat it as the moved culprit
        if anchored_a != anchored_b:
            return eb if anchored_a else ea
        return None

    def _fix_overlap(self, culprit, other):
        u = self.units.get(culprit)
        if not u or u.text_el is None:
            return
        ex, ey = self.role_expected(culprit)
        ax, ay = self.text_anchor_point(u.text_el)
        if ex is not None and abs(ax - ex) > 1.0:
            self.set_global_xy(u.text_el, gx=ex)
        if ey is not None:
            self.set_global_xy(u.text_el, gy=ey)
        # free texts: shift vertically away from the other box
        bo = self.unit_bbox(self.units[other]) if other in self.units else None
        bc = self.unit_bbox(u)
        if bo and bc and not (ey is not None):
            shift = (bc[3] - bc[1]) + 2.0
            if (bc[1] + bc[3]) / 2 <= (bo[1] + bo[3]) / 2:
                shift = -shift
            self.set_global_xy(u.text_el, gy=ay + shift)

    def _check_text_crossings(self):
        # curves (all panels) and frame borders -> user-unit polylines
        polylines = []
        for eid, u in self.units.items():
            if eid.startswith("curve-"):
                pts = self.unit_points(eid)
                if len(pts) >= 2:
                    polylines.append(pts)
        for fr in getattr(self, "frames", []):
            polylines.append([(fr[0], fr[1]), (fr[2], fr[1]), (fr[2], fr[3]),
                              (fr[0], fr[3]), (fr[0], fr[1])])
        candidates = [eid for eid in self.units
                      if re.match(r"^(plabel|name|legend|card)-", eid) and self.units[eid].text_el is not None]
        for eid in candidates:
            u = self.units[eid]
            bb = self.unit_bbox(u)
            if not bb:
                continue
            # core of the text box: strong penetration only
            w, h = bb[2] - bb[0], bb[3] - bb[1]
            core = (bb[0] + 0.22 * w, bb[1] + 0.25 * h, bb[2] - 0.22 * w, bb[3] - 0.25 * h)
            hit = False
            for pts in polylines:
                for (px, py) in pts:
                    if core[0] <= px <= core[2] and core[1] <= py <= core[3]:
                        hit = True
                        break
                if hit:
                    break
            if not hit:
                continue
            ex, ey = self.role_expected(eid)
            if ex is None and ey is None and eid.startswith("legend-"):
                m = re.match(r"^legend-(\d+)$", eid)
                h = self.units.get(f"leghandle-{m.group(1)}") if m else None
                if h and h.paint_els:
                    hb = self.doc.bbox(h.paint_els[0])
                    if hb:
                        center_y = (hb[1] + hb[3]) / 2
                        size = self.font_size_user(u.text_el)
                        ax, _ = self.text_anchor_point(u.text_el)
                        self.set_global_xy(u.text_el, gy=center_y + 0.32 * size)
                        ex = ax
            if ex is None and ey is None:
                # free card/legend text: move up out of the curve
                ax, ay = self.text_anchor_point(u.text_el)
                self.set_global_xy(u.text_el, gy=ay - (h + 2.0))
            else:
                ax, ay = self.text_anchor_point(u.text_el)
                if ex is not None:
                    self.set_global_xy(u.text_el, gx=ex)
                if ey is not None:
                    self.set_global_xy(u.text_el, gy=ey)
            self.log_change(eid, "xy", "crossing", "repositioned", "text on stroke/frame")
            self.add_issue(eid, "文字压线（与曲线或坐标轴框线相交）",
                           "将文字移动到不压线的规范位置（保持内容与字号）")

    # --------------------------------------------------------------- PNG check
    def check_png(self):
        if not self.width_cm:
            return
        info = fk.png_info(self.png_path) if self.png_path and os.path.isfile(self.png_path) else {"error": "missing"}
        problems = []
        if "error" in info:
            if self.png_path and os.path.isfile(self.png_path):
                problems.append("PNG 无法读取")
            else:
                problems.append("缺少 figure.png")
        else:
            dpi = info.get("dpi")
            dx = dy = None
            if isinstance(dpi, (tuple, list)) and len(dpi) >= 2:
                try:
                    dx, dy = float(dpi[0]), float(dpi[1])
                except (TypeError, ValueError):
                    dx = dy = None
            elif isinstance(dpi, (int, float)):
                dx = dy = float(dpi)
            if dx is None or dy is None:
                problems.append("PNG 缺少 dpi 元数据")
            else:
                if dx < 299.5 or dy < 299.5:
                    problems.append(f"PNG 分辨率低于 300 dpi（当前 {min(dx, dy):.0f} dpi）")
                elif abs(dx - dy) > 1.0:
                    problems.append("PNG 的 x/y dpi 元数据不一致")
                w_cm = info["width"] / dx * 2.54
                if abs(w_cm - self.width_cm) > 0.02:
                    problems.append("PNG 像素宽度与 dpi、width_cm 不一致"
                                    f"（{info['width']} px / {dx:.0f} dpi = {w_cm:.2f} cm，应为 {self.width_cm:g} cm）")
            # aspect ratio vs SVG canvas
            svg_ratio = self.doc.size["mm_w"] / self.doc.size["mm_h"]
            png_ratio = info["width"] / info["height"]
            if abs(png_ratio - svg_ratio) > 0.03:
                problems.append("PNG 宽高比与 figure.svg 画布不一致")
        if problems:
            self.add_issue("figure.png", "；".join(problems),
                           "以 300 dpi 从修复后的 figure.svg 重新导出，写入 dpi 元数据并满足 像素宽度/dpi == width_cm")

    # ------------------------------------------------------------------ output
    def geometry_hash(self, ids_prefix="curve-"):
        vals = []
        for eid, u in sorted(self.units.items()):
            if not eid.startswith(ids_prefix):
                continue
            for el in u.paint_els:
                tag = fk.local_name(el.tag)
                if tag in ("path", "polyline", "polygon"):
                    vals.append((eid, tag, el.get("d") or el.get("points") or ""))
        return fk.sha256_bytes(json.dumps(vals, ensure_ascii=False).encode("utf-8"))

    def run(self):
        fk.ensure_dir(self.out_dir)
        val = fk.Validation()
        if not self.svg_path:
            val.check("svg-present", False, "figure.svg missing")
            issues_path = os.path.join(self.out_dir, "issues.json")
            fk.write_json(issues_path, [])
            result = fk.base_result({}, CHALLENGE_ID, status="empty",
                                    summary="No figure.svg found in the XRD package.")
            result["skill_version"] = SKILL_VERSION
            result["missing"].append("figure.svg")
            fk.finalize(result, self.out_dir, val, [])
            return 0
        self.collect_units()
        self.prepare_data()
        self.calibrate()
        # hash/order of curve geometry must survive every annotation edit
        curve_before = self.geometry_hash("curve-")
        id_before = {el.get("id") for el in self.doc.root.iter() if el.get("id")}
        ntext_before = sum(1 for el in self.doc.root.iter() if fk.local_name(el.tag) == "text")
        self.check_names_and_legends()
        self.check_cards()
        self.check_panels()
        self.check_axis_titles()
        self.check_colors()
        self.check_peaks()
        self.check_sticks()
        self.check_ticks()
        self.check_fonts()
        self.check_outside_and_overlap()
        self.check_png()

        curve_after = self.geometry_hash("curve-")
        id_after = {el.get("id") for el in self.doc.root.iter() if el.get("id")}
        ntext_after = sum(1 for el in self.doc.root.iter() if fk.local_name(el.tag) == "text")
        val.check("curve-geometry-preserved", curve_before == curve_after,
                  "experimental curve path/points must stay byte-identical")
        val.check("element-ids-preserved", id_before == id_after, "all SVG element ids preserved")
        val.check("text-count-preserved", ntext_before == ntext_after, "no text elements added/removed")

        issues = [{"element": rec["element"],
                   "problem": "；".join(rec["problems"]),
                   "fix": "；".join(rec["fixes"])} for rec in self.records.values()]
        fixed_svg = os.path.join(self.out_dir, "figure.svg")
        self.doc.save(fixed_svg)
        png_path = os.path.join(self.out_dir, "figure.png")
        render_info = {}
        try:
            target_mm = self.width_cm * 10.0 if self.width_cm else None
            render_info = fk.render_svg_to_png(fixed_svg, png_path, dpi=300, width_mm=target_mm)
            val.check("png-rendered", True, json.dumps(render_info, ensure_ascii=False))
            pinfo = fk.png_info(png_path)
            dpi = pinfo.get("dpi") or (0, 0)
            dx = float(dpi[0]) if isinstance(dpi, (tuple, list)) else float(dpi or 0)
            val.check("png-readable", "error" not in pinfo, str(pinfo.get("error", "")))
            val.check("png-nonblank", pinfo.get("nonwhite_fraction", 0) > 0.005, "render is blank")
            val.check("png-dpi>=300", dx >= 299.5, f"dpi={dx}")
            if self.width_cm:
                w_cm = pinfo.get("width", 0) / dx * 2.54 if dx else 0
                val.check("png-width-dpi-width_cm", abs(w_cm - self.width_cm) <= 0.02,
                          f"{pinfo.get('width')} px / {dx} dpi = {w_cm:.3f} cm vs {self.width_cm} cm")
        except Exception as exc:  # noqa: BLE001
            val.check("png-rendered", False, str(exc))

        fk.write_json(os.path.join(self.out_dir, "issues.json"), issues)
        result = fk.base_result({}, CHALLENGE_ID, status="ok",
                                summary=f"XRD template check: {len(issues)} issue(s) repaired")
        result["skill_version"] = SKILL_VERSION
        result["sources"].append(fk.source_entry(self.svg_path, "figure_svg"))
        if self.data_path:
            result["sources"].append(fk.source_entry(self.data_path, "data"))
        if self.png_path:
            result["sources"].append(fk.source_entry(self.png_path, "figure_png"))
        result["issues"] = issues
        result["issues_summary"] = {"issues": len(issues)}
        result["change_records"] = self.changes
        result["checks"] = {
            "curve_geometry_preserved": curve_before == curve_after,
            "element_ids_preserved": id_before == id_after,
            "text_count_preserved": ntext_before == ntext_after,
            "width_cm": self.width_cm,
            "panel_box": {k: [round(x, 3) for x in v] for k, v in self.panel_box.items()},
            "render": render_info,
        }
        if not self.data_path:
            result["uncertainty"].append("data.json missing: only generic checks ran")
            result["status"] = "partial"
        artifacts = [fk.artifact_entry(fixed_svg, "svg", "repaired XRD two-panel figure"),
                     fk.artifact_entry(png_path, "png", "300 dpi bitmap re-exported from repaired SVG"),
                     fk.artifact_entry(os.path.join(self.out_dir, "issues.json"), "json",
                                       "per-element issues and fixes")]
        fk.finalize(result, self.out_dir, val, artifacts)
        print(json.dumps({"status": result["status"], "issues": len(issues),
                          "validation_ok": val.ok}, ensure_ascii=False))
        return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("package_dir", nargs="?", default=".")
    ap.add_argument("out_dir", nargs="?", default="out")
    args = ap.parse_args(argv)
    fixer = TemplateFixer(args.package_dir, args.out_dir)
    return fixer.run()


if __name__ == "__main__":
    raise SystemExit(main())
