#!/usr/bin/env python3
"""G03 - local edit with version preservation.

Applies only the requested attribute/text edits to an SVG (or a bounded colour
edit to a raster) and keeps every byte outside the target start tags intact.
A version manifest, a character-level diff and a protected-element hash check
prove that the rest of the figure did not move.

Multi-round cases are processed in order; each round must name the version it
was authored against.  A base-version mismatch stops that round instead of
silently editing the wrong drawing.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-0000dcf9"
ATTR_EDIT_KEYS = ("attribute", "attr", "property", "prop", "key")
# Deliberately narrower than SVG-Edit's sanitizer: this is an edit allowlist,
# not a promise to sanitize an untrusted document.  Unknown/event attributes
# are rejected instead of being spliced into an otherwise trusted figure.
PRESENTATION_PROPS = {
    "fill", "stroke", "color", "stop-color", "flood-color", "lighting-color",
    "stroke-width", "stroke-dasharray", "stroke-dashoffset", "stroke-linecap",
    "stroke-linejoin", "stroke-miterlimit", "opacity", "fill-opacity",
    "stroke-opacity", "stop-opacity", "flood-opacity", "fill-rule", "clip-rule",
    "font-size", "font-family", "font-weight", "font-style", "text-anchor",
    "letter-spacing", "word-spacing", "text-decoration", "dominant-baseline",
    "alignment-baseline", "visibility", "display", "overflow", "paint-order",
    "vector-effect", "shape-rendering", "image-rendering", "text-rendering",
    "clip-path", "mask", "filter", "marker-start", "marker-mid", "marker-end",
}
TAG_GEOMETRY_ATTRS = {
    "rect": {"x", "y", "width", "height", "rx", "ry"},
    "circle": {"cx", "cy", "r"}, "ellipse": {"cx", "cy", "rx", "ry"},
    "line": {"x1", "x2", "y1", "y2"}, "path": {"d"},
    "polygon": {"points"}, "polyline": {"points"},
    "image": {"x", "y", "width", "height", "preserveAspectRatio"},
    "use": {"x", "y", "width", "height", "href", "xlink:href"},
    "text": {"x", "y", "dx", "dy", "rotate", "textLength", "lengthAdjust"},
    "tspan": {"x", "y", "dx", "dy", "rotate", "textLength", "lengthAdjust"},
    "svg": {"x", "y", "width", "height", "viewBox", "preserveAspectRatio"},
    "symbol": {"viewBox", "preserveAspectRatio"}, "marker": {"viewBox", "preserveAspectRatio"},
    "pattern": {"x", "y", "width", "height", "viewBox"},
    "stop": {"offset"}, "linearGradient": {"x1", "x2", "y1", "y2"},
    "radialGradient": {"cx", "cy", "r", "fx", "fy"},
}
PAINT_ATTRS = {"fill", "stroke", "color", "stop-color", "flood-color", "lighting-color"}
OPACITY_ATTRS = {"opacity", "fill-opacity", "stroke-opacity", "stop-opacity",
                 "flood-opacity", "offset"}
NONNEGATIVE_LENGTH_ATTRS = {"width", "height", "r", "rx", "ry", "stroke-width",
                            "font-size", "textLength", "stroke-miterlimit"}
LENGTH_ATTRS = NONNEGATIVE_LENGTH_ATTRS | {
    "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "fx", "fy", "dx", "dy",
    "stroke-dashoffset", "letter-spacing", "word-spacing",
}
LOCAL_IRI_ONLY_ATTRS = {"clip-path", "mask", "filter", "marker-start", "marker-mid",
                        "marker-end", "href", "xlink:href"}
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
LENGTH_VALUE_RE = re.compile(rf"^{NUMBER}(?:px|pt|pc|mm|cm|in|em|ex|%)?$", re.I)
NUMBER_TOKEN_RE = re.compile(NUMBER)
PATH_TOKEN_RE = re.compile(r"[AaCcHhLlMmQqSsTtVvZz]|" + NUMBER)
TRANSFORM_RE = re.compile(r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)")


def _covered_tokens(text, token_re):
    """Tokenize numeric/path syntax and reject every uncovered character.

    SVG's ``comma-wsp`` is not an arbitrary run of commas.  In particular,
    leading/trailing/doubled commas and commas next to a path command produce
    malformed values that some renderers silently ignore.  Empty separators
    remain valid where the numeric tokens are self-delimiting (for example
    ``M0-1``).
    """
    tokens, pos = [], 0
    for match in token_re.finditer(text):
        token = match.group(0)
        gap = text[pos:match.start()]
        if not re.fullmatch(r"[\s,]*", gap):
            return None
        if "," in gap:
            previous = tokens[-1] if tokens else None
            if gap.count(",") != 1 or previous is None or \
                    previous[0].isalpha() or token[0].isalpha():
                return None
        tokens.append(token)
        pos = match.end()
    trailing = text[pos:]
    if not re.fullmatch(r"[\s,]*", trailing) or "," in trailing:
        return None
    for token in tokens:
        if token[0].isalpha():
            continue
        try:
            if not math.isfinite(float(token)):
                return None
        except ValueError:
            return None
    return tokens


def _valid_length_list(value, allow_empty=False):
    parts = [p for p in re.split(r"[\s,]+", value.strip()) if p]
    if not parts:
        return allow_empty
    return all(LENGTH_VALUE_RE.fullmatch(p) for p in parts)


def _valid_number_list(value):
    tokens = _covered_tokens(value, NUMBER_TOKEN_RE)
    return bool(tokens) and all(not t[0].isalpha() for t in tokens)


def _valid_path_data(value):
    if not value.strip():
        return True
    tokens = _covered_tokens(value, PATH_TOKEN_RE)
    if not tokens or tokens[0] not in ("M", "m"):
        # Every SVG path must establish its initial current point with moveto.
        return False
    segments, current = [], None
    for token in tokens:
        if token[0].isalpha():
            if current is not None:
                segments.append(current)
            current = [token, []]
        else:
            current[1].append(token)
    segments.append(current)
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4,
             "Q": 4, "T": 2, "A": 7}
    for command, nums in segments:
        op = command.upper()
        if op == "Z":
            if nums:
                return False
            continue
        n = arity.get(op)
        if n is None or not nums or len(nums) % n:
            return False
        if op == "A" and any(
                float(nums[i]) < 0 or float(nums[i + 1]) < 0 or
                nums[i + 3] not in ("0", "1") or nums[i + 4] not in ("0", "1")
                for i in range(0, len(nums), 7)):
            return False
    return True


def _valid_transform(value):
    transforms, pos = [], 0
    for match in TRANSFORM_RE.finditer(value):
        gap = value[pos:match.start()]
        if not re.fullmatch(r"[\s,]*", gap) or \
                ("," in gap and (not transforms or gap.count(",") != 1)):
            return False
        args = _covered_tokens(match.group(2), NUMBER_TOKEN_RE)
        if args is None:
            return False
        transforms.append((match.group(1), args))
        pos = match.end()
    trailing = value[pos:]
    if not transforms or not re.fullmatch(r"[\s,]*", trailing) or "," in trailing:
        return False
    for name, args in transforms:
        valid_counts = {"matrix": (6,), "translate": (1, 2), "scale": (1, 2),
                        "rotate": (1, 3), "skewX": (1,), "skewY": (1,)}
        if len(args) not in valid_counts[name]:
            return False
    return True


def _local_iris_only(value):
    urls = list(re.finditer(r"url\s*\(\s*([^\s)]+)\s*\)", value, re.I))
    if not urls or len(urls) != len(re.findall(r"url\s*\(", value, re.I)):
        return False
    return all(re.fullmatch(r"#[\w:.-]+", m.group(1)) for m in urls)


def validate_svg_attribute(tag_name, attr, value):
    """Validate an explicitly supported SVG edit without rewriting the document.

    This intentionally validates only the requested replacement value.  It does
    not claim that the rest of an untrusted SVG has been sanitized.
    """
    value = str(value)
    stripped = value.strip()
    if attr != "transform" and attr not in PRESENTATION_PROPS and \
            attr not in TAG_GEOMETRY_ATTRS.get(tag_name, set()):
        raise ValueError(f"attribute {attr!r} is not allowed on <{tag_name}>")
    if not stripped or len(value) > 1_000_000 or any(ord(c) < 32 and c not in "\t\n\r" for c in value):
        raise ValueError(f"attribute {attr!r} has an empty, oversized, or control-character value")
    if any(c in value for c in "<>&\"'") or any(c in value for c in ";{}"):
        raise ValueError(f"attribute {attr!r} contains markup/CSS delimiters")
    if re.search(r"(?:javascript|vbscript|data)\s*:", value, re.I):
        raise ValueError(f"attribute {attr!r} contains an active/external URI scheme")
    if "url(" in value.lower() and not _local_iris_only(value):
        raise ValueError(f"attribute {attr!r} permits only local url(#id) references")
    if attr in LOCAL_IRI_ONLY_ATTRS:
        if attr in ("href", "xlink:href"):
            if not re.fullmatch(r"#[\w:.-]+", stripped):
                raise ValueError(f"{attr} replacement must be a local #id reference")
        elif stripped != "none" and not re.fullmatch(r"url\(\s*#[\w:.-]+\s*\)", stripped, re.I):
            raise ValueError(f"{attr} must be none or one local url(#id) reference")
    elif attr in PAINT_ATTRS:
        hex_paint = r"#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]|[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{2})?)?"
        paint = rf"(?:none|transparent|currentColor|context-fill|context-stroke|inherit|{hex_paint}|[A-Za-z]+)"
        if not re.fullmatch(paint, stripped) and not re.fullmatch(
                rf"url\(\s*#[\w:.-]+\s*\)(?:\s+{paint})?", stripped, re.I):
            try:
                parsed = fk.parse_color(stripped)[0] if re.fullmatch(r"rgba?\([^)]*\)", stripped, re.I) else None
            except (ValueError, TypeError):
                parsed = None
            if parsed is None:
                raise ValueError(f"unsupported/non-deterministic paint value for {attr}: {stripped!r}")
    elif attr in OPACITY_ATTRS:
        try:
            number = float(stripped[:-1]) / 100 if stripped.endswith("%") else float(stripped)
        except ValueError:
            raise ValueError(f"{attr} must be a number from 0 to 1 (or percentage)")
        if not math.isfinite(number) or not 0 <= number <= 1:
            raise ValueError(f"{attr} must be a number from 0 to 1 (or percentage)")
    elif attr == "d":
        if not _valid_path_data(stripped):
            raise ValueError("path d has invalid commands, coordinates, or arc flags")
    elif attr == "points":
        if not _valid_number_list(stripped) or len(_covered_tokens(stripped, NUMBER_TOKEN_RE)) % 2:
            raise ValueError("points must contain numeric x/y pairs")
    elif attr == "viewBox":
        nums = _covered_tokens(stripped, NUMBER_TOKEN_RE)
        if not nums or len(nums) != 4 or float(nums[2]) <= 0 or float(nums[3]) <= 0:
            raise ValueError("viewBox must be four finite numbers with positive width/height")
    elif attr == "transform":
        if not _valid_transform(stripped):
            raise ValueError("unsupported or malformed SVG transform")
    elif attr in LENGTH_ATTRS:
        if attr in {"letter-spacing", "word-spacing"} and stripped == "normal":
            valid = True
        elif attr in {"x", "y", "dx", "dy"} and tag_name in {"text", "tspan"}:
            valid = _valid_length_list(stripped, allow_empty=False)
        else:
            valid = LENGTH_VALUE_RE.fullmatch(stripped) is not None
        if not valid:
            raise ValueError(f"{attr} must be a finite SVG length")
        if attr in NONNEGATIVE_LENGTH_ATTRS:
            number = float(re.match(NUMBER, stripped).group(0))
            if number < 0 or (attr == "stroke-miterlimit" and number < 1):
                raise ValueError(f"{attr} is outside its non-negative SVG range")
    elif attr in {"rotate"}:
        if not _valid_number_list(stripped):
            raise ValueError("rotate must be a finite number list")
    elif attr == "stroke-dasharray":
        if stripped != "none" and not _valid_length_list(stripped):
            raise ValueError("stroke-dasharray must be none or a list of SVG lengths")
        if stripped != "none" and any(float(re.match(NUMBER, p).group(0)) < 0
                                      for p in re.split(r"[\s,]+", stripped) if p):
            raise ValueError("stroke-dasharray lengths must be non-negative")
    elif attr == "preserveAspectRatio":
        align = r"(?:none|xMinYMin|xMidYMin|xMaxYMin|xMinYMid|xMidYMid|xMaxYMid|xMinYMax|xMidYMax|xMaxYMax)"
        if not re.fullmatch(rf"(?:defer\s+)?{align}(?:\s+(?:meet|slice))?", stripped):
            raise ValueError("invalid preserveAspectRatio value")
    elif attr == "lengthAdjust":
        if stripped not in ("spacing", "spacingAndGlyphs"):
            raise ValueError("lengthAdjust must be spacing or spacingAndGlyphs")
    elif attr == "font-family":
        if not re.fullmatch(r"[^\x00-\x1f;<>{}\[\]()]+", stripped):
            raise ValueError("font-family contains unsupported CSS syntax")
    elif attr == "font-weight":
        if stripped not in ("normal", "bold", "bolder", "lighter") and not re.fullmatch(r"[1-9]\d{0,2}", stripped):
            raise ValueError("font-weight must be a named weight or 1..999")
    elif attr == "font-style":
        if stripped not in ("normal", "italic", "oblique"):
            raise ValueError("font-style must be normal, italic, or oblique")
    elif attr == "fill-rule" or attr == "clip-rule":
        if stripped not in ("nonzero", "evenodd"):
            raise ValueError(f"{attr} must be nonzero or evenodd")
    elif attr == "stroke-linecap":
        if stripped not in ("butt", "round", "square"):
            raise ValueError("invalid stroke-linecap")
    elif attr == "stroke-linejoin":
        if stripped not in ("miter", "round", "bevel", "arcs", "miter-clip"):
            raise ValueError("invalid stroke-linejoin")
    elif attr == "text-anchor":
        if stripped not in ("start", "middle", "end"):
            raise ValueError("invalid text-anchor")
    elif attr == "visibility":
        if stripped not in ("visible", "hidden", "collapse"):
            raise ValueError("invalid visibility")
    elif attr == "vector-effect":
        if stripped not in ("none", "non-scaling-stroke", "non-scaling-size", "non-rotation", "fixed-position"):
            raise ValueError("invalid vector-effect")
    elif attr in {"shape-rendering", "image-rendering", "text-rendering", "display", "overflow",
                  "text-decoration", "dominant-baseline", "alignment-baseline", "paint-order"}:
        if not re.fullmatch(r"[A-Za-z][A-Za-z -]*", stripped):
            raise ValueError(f"{attr} must use plain CSS keywords")
    return attr


def _style_declaration_spans(text):
    """Yield top-level CSS declaration spans without splitting URLs/strings.

    A plain ``split(';')`` corrupts perfectly valid existing declarations such
    as ``stroke:url(data:image/svg+xml;base64,...)`` when an unrelated property
    is edited.  This small lexer only locates declaration boundaries; it does
    not reserialize or sanitize the pre-existing stylesheet.
    """
    start = 0
    i = 0
    quote = None
    escaped = False
    comment = False
    round_depth = square_depth = curly_depth = 0
    while i < len(text):
        ch = text[i]
        if comment:
            if text.startswith("*/", i):
                comment = False
                i += 2
                continue
            i += 1
            continue
        if quote is not None:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            i += 1
            continue
        if text.startswith("/*", i):
            comment = True
            i += 2
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "(":
            round_depth += 1
        elif ch == ")":
            round_depth = max(0, round_depth - 1)
        elif ch == "[":
            square_depth += 1
        elif ch == "]":
            square_depth = max(0, square_depth - 1)
        elif ch == "{":
            curly_depth += 1
        elif ch == "}":
            curly_depth = max(0, curly_depth - 1)
        elif ch == ";" and not (round_depth or square_depth or curly_depth):
            yield start, i
            start = i + 1
        i += 1
    yield start, len(text)


def replace_style_in_tag(tag_text, prop, value):
    """Set one inline declaration, retaining every unrelated CSS character."""
    m = re.search(r"(\sstyle\s*=\s*)(['\"])(.*?)\2", tag_text, re.S)
    if m:
        content = m.group(3)
        pieces, cursor, replacements = [], 0, 0
        for a, b in _style_declaration_spans(content):
            pieces.append(content[cursor:a])
            declaration = content[a:b]
            match = re.match(r"^(\s*)" + re.escape(prop) + r"(\s*:\s*)",
                             declaration, re.I)
            if match:
                old_value = declaration[match.end():]
                important = re.search(r"!\s*important\s*$", old_value, re.I)
                replacement = str(value)
                if important and not re.search(r"!\s*important\s*$", replacement, re.I):
                    replacement += " !important"
                pieces.append(declaration[:match.end()] + replacement)
                replacements += 1
            else:
                pieces.append(declaration)
            cursor = b
        pieces.append(content[cursor:])
        if not replacements:
            separator = "" if not content.strip() or content.rstrip().endswith(";") else ";"
            pieces.append(separator + (" " if content else "") + f"{prop}: {value}")
        new_style = "".join(pieces)
        return tag_text[:m.start(3)] + new_style + tag_text[m.end(3):]
    # no style attribute: append one
    idx = tag_text.rfind("/>")
    if idx == -1:
        idx = tag_text.rfind(">")
    return tag_text[:idx] + f' style="{prop}: {value}"' + tag_text[idx:]


def selector_id(target):
    if isinstance(target, dict):
        target = target.get("id") or target.get("target") or target.get("selector")
    if not isinstance(target, str):
        return None
    s = target.strip()
    if s.startswith("#"):
        return s[1:]
    m = re.match(r"^(?:[A-Za-z][\w-]*)?#([\w:.-]+)$", s)
    if m:
        return m.group(1)
    m = re.match(r"^id\s*=\s*['\"]?([^'\"]+)", s)
    if m:
        return m.group(1)
    if re.match(r"^[\w:.-]+$", s):
        return s
    return None


def normalized_protection_id(value):
    """Accept the same optional ``#`` spelling as target selectors."""
    return str(value).strip().lstrip("#")


def protected_list(case):
    out = []
    for key in ("protected", "protect", "locked", "protected_elements", "must_preserve",
                "protected_ids", "preserve"):
        v = fk.case_get(case, key)
        if isinstance(v, list):
            for x in v:
                if isinstance(x, str):
                    out.append({"kind": "id", "value": normalized_protection_id(x)})
                elif isinstance(x, dict):
                    if x.get("kind") in ("id", "region") and "value" in x:
                        out.append({"kind": x["kind"], "value": normalized_protection_id(x["value"])
                                            if x["kind"] == "id" else x["value"]})
                    elif x.get("id"):
                        out.append({"kind": "id", "value": normalized_protection_id(x["id"])})
                    elif all(k in x for k in ("x", "y", "width", "height")):
                        out.append({"kind": "region", "value": x})
                    elif "bbox" in x:
                        out.append({"kind": "region", "value": {"bbox": x["bbox"]}})
        elif isinstance(v, dict):
            if v.get("kind") in ("id", "region") and "value" in v:
                out.append({"kind": v["kind"], "value": normalized_protection_id(v["value"])
                                            if v["kind"] == "id" else v["value"]})
            elif v.get("id"):
                out.append({"kind": "id", "value": normalized_protection_id(v["id"])})
            elif "bbox" in v or all(k in v for k in ("x", "y", "width", "height")):
                out.append({"kind": "region", "value": v})
            else:
                for k, val in v.items():
                    if k in ("ids", "elements") and isinstance(val, list):
                        out.extend({"kind": "id", "value": normalized_protection_id(x)} for x in val)
                    elif k in ("regions", "boxes") and isinstance(val, list):
                        out.extend({"kind": "region", "value": x} for x in val)
    return out


def region_box(reg):
    if "bbox" in reg and isinstance(reg["bbox"], (list, tuple)) and len(reg["bbox"]) == 4:
        return tuple(float(x) for x in reg["bbox"])
    if all(k in reg for k in ("x", "y", "width", "height")):
        x, y, w, h = (float(reg[k]) for k in ("x", "y", "width", "height"))
        return (x, y, x + w, y + h)
    if all(k in reg for k in ("x", "y", "w", "h")):
        x, y, w, h = (float(reg[k]) for k in ("x", "y", "w", "h"))
        return (x, y, x + w, y + h)
    return None


def collect_rounds(case, input_dir):
    rounds = fk.case_get(case, "rounds", "iterations", "edits_rounds")
    if isinstance(rounds, list) and rounds:
        out = []
        for i, r in enumerate(rounds):
            if not isinstance(r, dict):
                continue
            edits = r.get("edits") or r.get("operations") or r.get("changes") or []
            out.append({
                "id": str(r.get("id") or r.get("round") or f"r{i + 1}"),
                "base_version": r.get("base_version") or r.get("base") or r.get("version") or
                                r.get("base_id"),
                "edits": edits if isinstance(edits, list) else [],
                "protected": r.get("protected") or [],
            })
        return out
    edits = fk.case_get(case, "edits", "operations", "changes", "local_edits") or []
    if isinstance(edits, dict):
        edits = edits.get("edits") or edits.get("operations") or []
    return [{"id": "r1", "base_version": fk.case_get(case, "base_version", "base_id", "version"),
             "edits": edits if isinstance(edits, list) else [], "protected": []}]


def version_files(case, input_dir):
    versions = fk.case_get(case, "versions", "version_files", "history") or []
    out = {}
    if isinstance(versions, dict):
        versions = [{"id": k, **v} if isinstance(v, dict) else {"id": k, "path": v}
                    for k, v in versions.items()]
    if isinstance(versions, list):
        for v in versions:
            if isinstance(v, str):
                p = fk.resolve_path(v, input_dir)
                if p and os.path.isfile(p):
                    out[Path(v).stem] = p
            elif isinstance(v, dict):
                vid = str(v.get("id") or v.get("version") or v.get("name") or "")
                p = fk.resolve_path(v.get("path") or v.get("file") or v.get("svg"), input_dir)
                if vid and p and os.path.isfile(p):
                    out[vid] = p
    return out


def base_file(case, input_dir, versions, rounds):
    """Resolve the declared base without turning an unknown id into latest.

    An explicitly requested version takes precedence over auto-discovery.  If a
    version catalogue exists but the requested id is absent, returning ``None``
    is intentional: the caller must report an error rather than edit whatever
    file happens to be current.
    """
    want = rounds[0].get("base_version") if rounds else None
    if want is None or not str(want).strip():
        # A round may omit its parent for the single-chain convenience.  The
        # top-level declaration must still win over catalogue insertion order.
        want = fk.case_get(case, "base_version", "base_id", "version")
    declared_catalog = fk.case_get(case, "versions", "version_files", "history")
    if want is not None and str(want).strip() and declared_catalog:
        return versions.get(str(want))
    for key in ("base", "base_figure", "figure", "svg", "input_figure", "source"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p):
            return p
    if want and want in versions:
        return versions[want]
    if versions:
        return list(versions.values())[-1]
    for ext in (".svg", ".png", ".jpg", ".jpeg"):
        p = fk.find_in_dir(input_dir, (), (ext,))
        if p and os.path.basename(p).lower() != "case.json":
            return p
    return None


def edit_target_id(edit):
    if not isinstance(edit, dict):
        return None
    target = edit.get("target") or edit.get("element") or edit.get("element_id") or \
        edit.get("selector") or edit.get("id")
    return selector_id(target)


def effective_protected(manifest, rnd):
    extra = protected_list({"protected": rnd.get("protected") or []})
    return list(manifest.get("protected") or []) + extra


def protection_regions(protections):
    """Return (boxes, invalid_records) for id/region protection declarations."""
    boxes, invalid = [], []
    for p in protections:
        if not isinstance(p, dict) or p.get("kind") != "region":
            continue
        try:
            box = region_box(p.get("value") or {})
        except (TypeError, ValueError) as exc:
            box = None
        if box is not None:
            try:
                box = tuple(float(v) for v in box)
            except (TypeError, ValueError):
                box = None
        if box is None or len(box) != 4 or not all(math.isfinite(v) for v in box) or \
                box[2] < box[0] or box[3] < box[1]:
            invalid.append({"protection": p,
                            "reason": "protected region must be finite and have non-negative extent"})
        else:
            boxes.append(box)
    return boxes, invalid


def round_base_error(rnd, current_id, known_version_ids):
    """Shared SVG/raster optimistic-concurrency check.

    A supplied base id must both exist and equal the actual parent.  Missing
    base_version retains the original single-chain convenience: current parent.
    """
    want = rnd.get("base_version")
    if want is None or not str(want).strip():
        return None
    want = str(want)
    if want not in {str(x) for x in known_version_ids}:
        return {"status": "base_mismatch", "requested": want, "current": current_id,
                "reason": f"requested base version {want} does not exist"}
    if want != str(current_id):
        return {"status": "base_mismatch", "requested": want, "current": current_id,
                "reason": f"requested parent {want} is not current version {current_id}"}
    return None


def svg_protection_conflicts(doc, edits, protections):
    """Block protected targets, their descendants/ancestors and region hits."""
    protected_ids = {str(p["value"]) for p in protections
                     if isinstance(p, dict) and p.get("kind") == "id"}
    regions, invalid = protection_regions(protections)
    conflicts = list(invalid)
    for i, edit in enumerate(edits):
        eid = edit_target_id(edit)
        if not eid:
            continue
        el = doc.get_element_by_id(eid)
        if el is None:
            continue
        ancestors = []
        cur = el
        while cur is not None:
            pid = cur.get("id")
            if pid in protected_ids:
                ancestors.append(pid)
            cur = doc.parent.get(cur)
        descendants = [node.get("id") for node in el.iter()
                       if node is not el and node.get("id") in protected_ids]
        if ancestors or descendants:
            conflicts.append({"edit_index": i, "target": eid,
                              "protected_ancestors": ancestors,
                              "protected_descendants": descendants,
                              "reason": "target is, contains, or descends from a protected element"})
            continue
        bb = doc.bbox(el)
        hits = [list(rb) for rb in regions if bb and fk.bbox_intersects(bb, rb)]
        if hits:
            conflicts.append({"edit_index": i, "target": eid,
                              "regions": hits, "reason": "target intersects protected region"})
    return conflicts


def raster_suffix(path):
    return ".jpg" if str(path).lower().endswith((".jpg", ".jpeg")) else ".png"


def discard_file(path):
    try:
        if path and os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def edit_kind(edit):
    if any(k in edit for k in ("text", "new_text", "content", "replacement_text")):
        return "text"
    if "replace_with" in edit or "replacement_svg" in edit:
        return "replace"
    return "attribute"


def apply_svg_edit(html, edit):
    """Apply one edit by splicing the exact start-tag/inner-text span.

    Returns (new_html, applied_record) or raises ValueError with a reason.
    """
    target = edit.get("target") or edit.get("element") or edit.get("element_id") or \
        edit.get("selector") or edit.get("id")
    eid = selector_id(target)
    if not eid:
        raise ValueError("edit has no resolvable element id")
    kind = edit_kind(edit)
    span = fk.attr_span(html, eid)
    if not span:
        raise ValueError(f"element #{eid} not found")
    tag_text = html[span[0]:span[1]]
    record = {"target": "#" + eid, "kind": kind, "span": [span[0], span[1]]}
    if kind == "text":
        inner = fk.inner_span(html, eid)
        if not inner:
            raise ValueError(f"#{eid} is not a simple <text> element")
        new_text = None
        for key in ("text", "new_text", "content", "replacement_text"):
            if key in edit and edit[key] is not None:
                new_text = edit[key]
                break
        if new_text is None:
            raise ValueError("text edit has no replacement text")
        # Empty text and numeric zero are real replacements, not missing values.
        new_text = str(new_text)
        before = html[inner[0]:inner[1]]
        # keep XML escaping correct
        escaped = (new_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        new_html = html[:inner[0]] + escaped + html[inner[1]:]
        record.update({"before": before, "after": escaped, "attribute": "text",
                       "span": [inner[0], inner[0] + len(escaped)]})
        return new_html, record
    if kind == "replace":
        raise ValueError("whole-element replacement is not a local edit; use attribute/text edits")
    attr = None
    for k in ATTR_EDIT_KEYS:
        if edit.get(k):
            attr = str(edit[k])
            break
    if not attr:
        raise ValueError("attribute edit has no attribute name")
    value = edit.get("value")
    if value is None:
        value = edit.get("to", edit.get("new"))
    if value is None:
        raise ValueError("attribute edit has no value")
    tag_match = re.match(r"<(?:[A-Za-z_][\w.-]*:)?([A-Za-z_][\w.-]*)\b", tag_text)
    if not tag_match:
        raise ValueError("target start tag has no resolvable SVG element name")
    validate_svg_attribute(tag_match.group(1), attr, str(value))
    # Presentation attributes are real SVG attributes, not merely a JSON claim.
    # Some renderer chains (notably lightweight SVG importers) do not honour a
    # newly added inline style reliably.  Write the presentation attribute and,
    # only when an inline declaration already exists, synchronize that too.
    new_tag = fk.replace_or_insert_attr(tag_text, attr, str(value))
    style_match = re.search(r"(\sstyle\s*=\s*)(['\"])(.*?)\2", tag_text, re.S)
    if attr in PRESENTATION_PROPS and style_match and attr in fk.parse_style(style_match.group(3)):
        new_tag = replace_style_in_tag(new_tag, attr, str(value))
    before = html[span[0]:span[1]]
    new_html = html[:span[0]] + new_tag + html[span[1]:]
    record.update({"before": before, "after": new_tag, "attribute": attr,
                   "value": str(value), "span": [span[0], span[0] + len(new_tag)]})
    return new_html, record


def apply_svg_edits(html, edits):
    applied, failures = [], []
    for i, edit in enumerate(edits):
        if not isinstance(edit, dict):
            failures.append({"edit_index": i, "reason": "edit is not an object"})
            continue
        try:
            html, rec = apply_svg_edit(html, edit)
            rec["edit_index"] = i
            rec["edit_id"] = edit.get("id") or f"e{i + 1}"
            applied.append(rec)
        except ValueError as exc:
            failures.append({"edit_index": i, "edit": edit, "reason": str(exc)})
    return html, applied, failures


def changed_opcodes(a, b):
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return [op for op in sm.get_opcodes() if op[0] != "equal"]


def check_spans_inside(opcodes, spans):
    """Every changed character range must sit inside a recorded edit span."""
    out = []
    for tag, i1, i2, _j1, _j2 in opcodes:
        inside = any(i1 >= s[0] - 2 and i2 <= s[1] + 2 for s in spans)
        out.append({"tag": tag, "old": [i1, i2], "inside_target": inside})
    return out


def _merge_spans(spans):
    spans = sorted(spans)
    merged = []
    for s in spans:
        if merged and s[0] <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], s[1]))
        else:
            merged.append(tuple(s))
    return merged


def _remove_spans(text, spans):
    for a, b in reversed(_merge_spans(spans)):
        text = text[:a] + text[b:]
    return text


def verify_outside_equal(base_html, final_html, applied):
    """Strong proof: after deleting every edited span, the bytes must be equal."""
    # One element can receive both an attribute and a text edit in one round.
    # Remove each kind of edited span; a single kind-per-id map would leave the
    # other legitimate change looking like collateral damage.
    targets = sorted({(rec["target"].lstrip("#"), rec["kind"]) for rec in applied})
    sa, sb = [], []
    missing = []
    for eid, kind in targets:
        if kind == "text":
            a = fk.inner_span(base_html, eid)
            b = fk.inner_span(final_html, eid)
        else:
            a = fk.attr_span(base_html, eid)
            b = fk.attr_span(final_html, eid)
        if not a or not b:
            missing.append(eid)
            continue
        sa.append(a)
        sb.append(b)
    if missing:
        return False, {"missing_elements": missing}
    left = _remove_spans(base_html, sa)
    right = _remove_spans(final_html, sb)
    return left == right, {"removed_base_spans": len(sa), "removed_final_spans": len(sb),
                           "outside_bytes": len(left)}


def pixel_difference_proof(before, after, edit_boxes=(), protected_regions=()):
    """Compare every channel of every pixel, without RGBA ``getbbox``.

    Pillow's RGBA ``getbbox()`` defaults to alpha-only and can therefore hide
    RGB changes.  This explicit scan also avoids making numpy a hard dependency.
    Boxes use half-open pixel coordinates: [x0, y0, x1, y1).
    """
    if before.size != after.size:
        raise ValueError(f"image dimensions differ: {before.size} != {after.size}")
    width, height = before.size
    a = before.convert("RGBA")
    b = after.convert("RGBA")
    edit_boxes = [tuple(int(v) for v in box) for box in (edit_boxes or [])]
    protected_regions = [tuple(int(float(v)) for v in box) for box in (protected_regions or [])]
    changed = outside = protected = 0
    minx, miny, maxx, maxy = width, height, -1, -1
    for index, (pa, pb) in enumerate(zip(fk.pixel_data(a), fk.pixel_data(b))):
        if pa == pb:
            continue
        y, x = divmod(index, width)
        changed += 1
        minx, miny = min(minx, x), min(miny, y)
        maxx, maxy = max(maxx, x), max(maxy, y)
        in_target = any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in edit_boxes)
        if not in_target:
            outside += 1
        if any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in protected_regions):
            protected += 1
    return {"changed_bbox": None if maxx < 0 else [minx, miny, maxx + 1, maxy + 1],
            "pixels_changed": changed,
            "pixels_changed_outside_target": outside,
            "pixels_changed_in_protected": protected}


def create_visual_comparison(base, final, out_dir, is_svg, after_render_info=None):
    """Create real before/after/diff images and independently checkable metrics.

    SVG inputs are rendered through the same declared renderer chain as the
    final preview.  Raster inputs are compared after decoding, so JPEG codec
    drift remains visible instead of being hidden by a byte-only statement.
    """
    from PIL import Image, ImageDraw  # type: ignore

    out_dir = Path(out_dir)
    before_png = out_dir / "before.png"
    comparison_png = out_dir / "comparison.png"
    pixel_diff_png = out_dir / "pixel_diff.png"
    # Reusing --out must never leave a stale diff that looks like this run's.
    for generated in (before_png, comparison_png, pixel_diff_png, out_dir / "comparison.json"):
        discard_file(generated)
    if is_svg:
        before_render_info = fk.render_svg_to_png(str(base), str(before_png), dpi=300)
    else:
        with Image.open(base) as source:
            source_info = {"format": source.format, "size": list(source.size)}
            source.convert("RGBA").save(before_png, "PNG", optimize=False)
        before_render_info = {"renderer": "Pillow decode", **source_info}
    with Image.open(before_png) as image:
        before = image.convert("RGBA")
        before.load()
    with Image.open(final) as image:
        after_format = image.format
        after = image.convert("RGBA")
        after.load()

    same_layout = before.size == after.size
    diff_image = None
    if same_layout:
        proof = pixel_difference_proof(before, after)
        diff_image = Image.new("RGBA", before.size)
        pixels = []
        for old, new in zip(fk.pixel_data(before), fk.pixel_data(after)):
            if old != new:
                pixels.append((255, 0, 128, 255))
            else:
                r, g, b, a = new
                grey = round((0.2126 * r + 0.7152 * g + 0.0722 * b) * (a / 255) +
                             255 * (1 - a / 255))
                shade = max(190, min(250, 190 + round(grey * 0.235)))
                pixels.append((shade, shade, shade, 255))
        diff_image.putdata(pixels)
        diff_image.save(pixel_diff_png, "PNG", optimize=False)
        pixel_report = {
            "comparable": True, "path": fk.rel(pixel_diff_png, out_dir),
            "sha256": fk.sha256(pixel_diff_png), "method": "exact RGBA channel equality",
            "pixels_changed": proof["pixels_changed"], "changed_bbox": proof["changed_bbox"],
            "total_pixels": before.width * before.height,
            "fraction_changed": proof["pixels_changed"] / max(1, before.width * before.height),
        }
    else:
        pixel_report = {
            "comparable": False, "path": None, "pixels_changed": None, "changed_bbox": None,
            "reason": f"layout differs: before {before.size}, after {after.size}; no resized fake diff",
        }

    panels = [before, after]
    labels = ["BEFORE", "AFTER"]
    footers = [f"decoded/rendered {before.width} x {before.height} px",
               f"decoded/rendered {after.width} x {after.height} px"]
    if diff_image is not None:
        panels.append(diff_image)
        labels.append("EXACT RGBA DIFF")
        footers.append(f"{pixel_report['pixels_changed']} changed pixel(s); magenta = changed")
    else:
        placeholder = Image.new("RGBA", (max(before.width, after.width),
                                        max(before.height, after.height)), (250, 250, 250, 255))
        ImageDraw.Draw(placeholder).multiline_text((12, 12), "LAYOUT DIFFERENT\nPIXEL DIFF N/A\n(no resizing)",
                                                  fill=(120, 30, 30, 255), spacing=8)
        panels.append(placeholder)
        labels.append("DIFF UNAVAILABLE")
        footers.append("source dimensions differ; no pixel count claimed")

    # Only the contact-sheet panels are scaled; before.png and pixel_diff.png
    # retain their original decoded/rendered dimensions for independent checks.
    cell_w = min(900, max(320, *(im.width for im in panels)))
    cell_h = min(640, max(200, *(im.height for im in panels)))
    margin, label_h, footer_h = 12, 28, 28
    sheet = Image.new("RGB", (margin + 3 * (cell_w + margin), label_h + cell_h + footer_h + 2 * margin),
                      (242, 244, 247))
    draw = ImageDraw.Draw(sheet)
    resampling = getattr(Image, "Resampling", Image).LANCZOS
    for index, (image, label, footer) in enumerate(zip(panels, labels, footers)):
        thumb = Image.new("RGBA", image.size, (255, 255, 255, 255))
        thumb.alpha_composite(image)
        thumb.thumbnail((cell_w, cell_h), resampling)
        x0 = margin + index * (cell_w + margin)
        y0 = margin + label_h
        draw.text((x0 + 6, margin + 7), label, fill=(20, 25, 35))
        px = x0 + (cell_w - thumb.width) // 2
        py = y0 + (cell_h - thumb.height) // 2
        sheet.paste(thumb.convert("RGB"), (px, py))
        draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + cell_h - 1), outline=(190, 195, 205))
        draw.text((x0 + 6, y0 + cell_h + 7), footer, fill=(45, 50, 60))
    sheet.save(comparison_png, "PNG", optimize=False)

    report = {
        "schema": "bohrium-graphics/visual-comparison@1",
        "before": {"source": str(base).replace("\\", "/"), "source_sha256": fk.sha256(base),
                   "png": fk.rel(before_png, out_dir), "png_sha256": fk.sha256(before_png),
                   "size": list(before.size)},
        "after": {"source": str(final).replace("\\", "/"), "source_sha256": fk.sha256(final),
                  "png": fk.rel(final, out_dir), "png_sha256": fk.sha256(final),
                  "size": list(after.size), "decoded_format": after_format},
        "comparison": {"path": fk.rel(comparison_png, out_dir), "sha256": fk.sha256(comparison_png),
                       "size": list(sheet.size), "display": "BEFORE | AFTER | EXACT RGBA DIFF"},
        "pixel_diff": pixel_report,
        "rendering": {"before": before_render_info, "after": after_render_info},
        "legend": "Contact-sheet panels may be rescaled for viewing; magenta pixels in pixel_diff.png mark exact RGBA changes at source resolution.",
    }
    fk.write_json(out_dir / "comparison.json", report)
    return report


def _raster_output_image(im, output_format):
    from PIL import Image  # type: ignore
    if output_format != "JPEG":
        return im
    # JPEG has no alpha channel.  Composite honestly onto white rather than
    # discarding alpha or labelling RGBA bytes as a JPEG.
    background = Image.new("RGBA", im.size, (255, 255, 255, 255))
    background.alpha_composite(im.convert("RGBA"))
    return background.convert("RGB")


def raster_edit(src, dst, edits, protected_regions=()):
    try:
        from PIL import Image  # type: ignore
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Pillow missing: {exc}")
    output_format = "JPEG" if raster_suffix(dst) == ".jpg" else "PNG"
    with Image.open(src) as source:
        source = source.convert("RGBA")
        orig = _raster_output_image(source, output_format).convert("RGBA") \
            if output_format == "JPEG" else source.copy()
    im = orig.copy()
    applied, failures, conflicts = [], [], []
    protected_regions = [tuple(float(v) for v in box) for box in (protected_regions or [])]
    for i, e in enumerate(edits):
        if not isinstance(e, dict):
            failures.append({"edit_index": i, "reason": "not an object"})
            continue
        box = e.get("bbox") or e.get("box") or e.get("region")
        if isinstance(box, dict):
            try:
                box = region_box(box)
            except (TypeError, ValueError):
                box = None
        value = e.get("value") or e.get("to") or e.get("color")
        if not box or value is None:
            failures.append({"edit_index": i, "reason": "raster edit needs bbox and value"})
            continue
        try:
            x0, y0, x1, y1 = [int(round(float(v))) for v in box]
        except (TypeError, ValueError):
            failures.append({"edit_index": i, "reason": "raster bbox is not numeric"})
            continue
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(im.width, x1), min(im.height, y1)
        if x1 <= x0 or y1 <= y0:
            failures.append({"edit_index": i, "reason": "raster bbox is empty after clipping"})
            continue
        target_box = (x0, y0, x1, y1)
        hits = [list(rb) for rb in protected_regions
                if fk.bbox_intersects(target_box, rb)]
        if hits:
            rec = {"edit_index": i, "edit_id": e.get("id") or f"e{i + 1}",
                   "bbox": list(target_box), "regions": hits,
                   "reason": "raster target intersects protected region"}
            failures.append(dict(rec, protected_conflict=True))
            conflicts.append(rec)
            continue
        target_rgb = fk.color_rgb(value)
        if target_rgb is None:
            failures.append({"edit_index": i, "reason": f"unknown replacement colour: {value}"})
            continue
        pix = im.load()
        changed = 0
        for yy in range(y0, y1):
            for xx in range(x0, x1):
                old = pix[xx, yy]
                r, g, b, a = old
                if a == 0 or (r > 248 and g > 248 and b > 248):
                    continue
                # Keep the local luminance structure instead of a flat fill.
                lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
                new = (int(target_rgb[0] * (0.35 + 0.65 * lum)),
                       int(target_rgb[1] * (0.35 + 0.65 * lum)),
                       int(target_rgb[2] * (0.35 + 0.65 * lum)), a)
                if new != old:
                    pix[xx, yy] = new
                    changed += 1
        if changed == 0:
            failures.append({"edit_index": i, "reason": "no editable pixel changed in target"})
            continue
        applied.append({"edit_index": i, "edit_id": e.get("id") or f"e{i + 1}",
                        "kind": "raster_recolor", "bbox": list(target_box),
                        "value": value, "changed_pixels": changed})
    edit_boxes = [e["bbox"] for e in applied]
    working = pixel_difference_proof(orig, im, edit_boxes, protected_regions)
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    _raster_output_image(im, output_format).save(
        dst, output_format, quality=100, subsampling=0, optimize=False)
    with Image.open(dst) as saved:
        encoded_image = saved.convert("RGBA")
        encoded = pixel_difference_proof(orig, encoded_image, edit_boxes, protected_regions)
    proof = dict(working)
    proof.update({
        "output_format": output_format,
        "protected_conflicts": conflicts,
        "encoded_changed_bbox": encoded["changed_bbox"],
        "encoded_pixels_changed": encoded["pixels_changed"],
        "encoded_pixels_changed_outside_target": encoded["pixels_changed_outside_target"],
        "encoded_pixels_changed_in_protected": encoded["pixels_changed_in_protected"],
        "codec_note": ("JPEG re-encoding may alter pixels outside edit boxes; "
                       "these are reported separately from the lossless working-image proof.")
        if output_format == "JPEG" else "PNG is lossless; encoded proof must equal working proof.",
    })
    return applied, failures, proof


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    if args.positional:
        if len(args.positional) >= 1 and os.path.isfile(args.positional[0]):
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
    input_path = os.path.abspath(args.input)
    input_dir = os.path.dirname(input_path)
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    case = fk.load_case(input_path)
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No edit applied.")
    result["sources"].append(fk.source_entry(input_path, "case"))
    val = fk.Validation()

    versions = version_files(case, input_dir)
    rounds = collect_rounds(case, input_dir)
    base = base_file(case, input_dir, versions, rounds)
    requested_base = rounds[0].get("base_version") if rounds else None
    if requested_base is None or not str(requested_base).strip():
        requested_base = fk.case_get(case, "base_version", "base_id", "version")
    if not base:
        declared_catalog = fk.case_get(case, "versions", "version_files", "history")
        unknown_version = bool(requested_base and declared_catalog)
        result["status"] = "error" if unknown_version else "empty"
        result["summary"] = (f"Requested base version {requested_base} does not exist."
                             if unknown_version else "No base figure found.")
        result["missing"].append(f"base version {requested_base}" if unknown_version else "base figure")
        if unknown_version:
            val.check("base-version", False, result["summary"])
        fk.finalize(result, out_dir, val, [])
        print(("ERROR: " if unknown_version else "EMPTY: ") + result["summary"])
        return 1 if unknown_version else 0

    is_svg = base.lower().endswith(".svg")
    output_ext = ".svg" if is_svg else raster_suffix(base)
    output_kind = "svg" if is_svg else ("jpeg" if output_ext == ".jpg" else "png")
    all_applied, all_failures = [], []
    manifest = {
        "schema": "bohrium-graphics/version-manifest@1",
        "case_id": fk.case_id_of(case),
        "mode": "svg" if is_svg else "raster",
        "input_format": "svg" if is_svg else output_kind,
        "versions": [],
        "rounds": [],
        "protected": protected_list(case),
        "transaction": "a candidate replaces no version until all protection/integrity checks pass",
    }
    current_path = base
    current_id = None
    for vid, p in versions.items():
        if os.path.abspath(p) == os.path.abspath(base):
            current_id = str(vid)
            break
    declared_id = fk.case_get(case, "base_version", "base_id", "version")
    current_id = current_id or (str(declared_id) if declared_id else "v0")
    known_version_ids = {str(v) for v in versions} | {current_id}

    # Snapshot the real base in its real format; never label JPEG bytes as PNG.
    base_copy = os.path.join(out_dir, "versions", f"{fk.safe_name(current_id, 'v0')}{output_ext}")
    committed_version_paths = {os.path.normcase(os.path.abspath(base_copy))}
    fk.ensure_dir(os.path.dirname(base_copy))
    import shutil
    if is_svg:
        fk.write_text(base_copy, fk.read_utf8_text(base))
    else:
        shutil.copyfile(base, base_copy)
    manifest["versions"].append({
        "id": current_id, "parent": None, "source": base, "path": base_copy,
        "sha256": fk.sha256(base_copy), "role": "input", "edits": [],
        "protected_hashes": {}, "protected_ok": True,
    })
    result["sources"].append(fk.source_entry(base, "base"))
    requested_total = sum(len(r.get("edits") or []) for r in rounds)

    html = None
    doc = None
    protected_hashes = {}
    if is_svg:
        html = fk.read_utf8_text(base)
        try:
            doc = fk.SVGDocument(base)
        except Exception as exc:  # noqa: BLE001
            result["status"] = "error"
            result["summary"] = f"Base SVG cannot be parsed: {exc}"
            val.check("base-svg-parse", False, str(exc))
            fk.finalize(result, out_dir, val, [])
            print("ERROR: invalid SVG")
            return 1
        for p in manifest["protected"]:
            if p.get("kind") != "id":
                continue
            eid = str(p["value"])
            el = doc.get_element_by_id(eid)
            if el is None:
                result["uncertainty"].append(f"protected id #{eid} not found")
                val.check(f"protected-present:base:{eid}", False, "protected id not found")
            else:
                protected_hashes[eid] = fk.stable_hash_subtree(el)
        manifest["versions"][0]["protected_hashes"] = dict(protected_hashes)

    for rnd in rounds:
        rid = str(rnd["id"])
        safe_rid = fk.safe_name(rid, "round")
        base_error = round_base_error(rnd, current_id, known_version_ids)
        if base_error:
            result["uncertainty"].append(f"round {rid}: {base_error['reason']}; round rejected")
            manifest["rounds"].append({"id": rid, **base_error})
            val.check(f"round-base:{rid}", False, base_error["reason"])
            continue
        if rid in {str(x) for x in known_version_ids}:
            reason = f"output version id {rid} already exists; refusing to overwrite history"
            manifest["rounds"].append({"id": rid, "status": "version_conflict",
                                       "current": current_id, "reason": reason})
            val.check(f"round-version-id:{rid}", False, reason)
            continue
        version_path = os.path.join(out_dir, "versions", f"{safe_rid}{output_ext}")
        version_path_key = os.path.normcase(os.path.abspath(version_path))
        if version_path_key in committed_version_paths:
            reason = (f"output version id {rid} maps to snapshot path {version_path} "
                      "already used in this chain; refusing to overwrite history")
            manifest["rounds"].append({"id": rid, "status": "version_conflict",
                                       "base": current_id, "current": current_id,
                                       "path": version_path, "reason": reason})
            val.check(f"round-version-path:{rid}", False, reason)
            continue
        protections = effective_protected(manifest, rnd)
        regions, invalid_regions = protection_regions(protections)
        if invalid_regions:
            reason = "invalid protected region declaration"
            manifest["rounds"].append({"id": rid, "status": "protection_invalid",
                                       "base": current_id, "errors": invalid_regions})
            val.check(f"round-protected-region:{rid}", False, reason)
            continue

        if is_svg:
            conflicts = svg_protection_conflicts(doc, rnd["edits"], protections)
            if conflicts:
                targets = sorted({str(c.get("target")) for c in conflicts if c.get("target")})
                result["uncertainty"].append(
                    f"round {rid}: protected target conflict {targets}; entire round rolled back")
                manifest["rounds"].append({"id": rid, "status": "protected_conflict",
                                           "base": current_id, "conflicts": conflicts})
                val.check(f"round-protected:{rid}", False,
                          "target is protected/descendant/ancestor or intersects protected region")
                continue
            candidate_html, applied, failures = apply_svg_edits(html, rnd["edits"])
            for failure in failures:
                record = {"round": rid, **failure}
                all_failures.append(record)
                val.check(f"edit:{rid}:{failure['edit_index']}", False, failure["reason"])
            if not applied:
                discard = "failed" if failures else "no_edits"
                manifest["rounds"].append({"id": rid, "status": discard, "base": current_id,
                                           "edits_applied": 0, "edits_failed": len(failures)})
                continue
            outside_ok, outside_proof = verify_outside_equal(html, candidate_html, applied)
            if not outside_ok:
                manifest["rounds"].append({"id": rid, "status": "outside_changed",
                                           "base": current_id, "proof": outside_proof})
                val.check(f"round-outside:{rid}", False,
                          f"bytes outside edited spans differ: {outside_proof}")
                continue

            tmp = os.path.join(out_dir, "versions", f"_tmp_{safe_rid}.svg")
            fk.write_text(tmp, candidate_html)
            try:
                ndoc = fk.SVGDocument(tmp)
            except Exception as exc:  # noqa: BLE001
                discard_file(tmp)
                manifest["rounds"].append({"id": rid, "status": "parse_failed",
                                           "base": current_id, "reason": str(exc)})
                val.check(f"round-parse:{rid}", False, str(exc))
                continue

            protection_checks = []
            for p in protections:
                if p.get("kind") != "id":
                    continue
                eid = str(p["value"])
                before_el = doc.get_element_by_id(eid)
                after_el = ndoc.get_element_by_id(eid)
                expected = protected_hashes.get(eid)
                if expected is None and before_el is not None:
                    expected = fk.stable_hash_subtree(before_el)
                actual = fk.stable_hash_subtree(after_el) if after_el is not None else None
                ok = expected is not None and expected == actual
                protection_checks.append({"id": eid, "before": expected,
                                          "after": actual, "ok": ok})
            # An edit may move a previously outside target into a protected box.
            for rec in applied:
                eid = rec["target"].lstrip("#")
                moved = ndoc.get_element_by_id(eid)
                bb = ndoc.bbox(moved) if moved is not None else None
                hits = [list(rb) for rb in regions if bb and fk.bbox_intersects(bb, rb)]
                if hits:
                    protection_checks.append({"target": eid, "regions": hits, "ok": False,
                                              "reason": "edited target intersects protected region after edit"})
            prot_ok = all(c.get("ok") for c in protection_checks)
            if not prot_ok:
                discard_file(tmp)
                manifest["rounds"].append({"id": rid, "status": "protection_failed",
                                           "base": current_id, "protection_checks": protection_checks,
                                           "rolled_back": True})
                val.check(f"protected:{rid}", False,
                          "protected subtree/region changed; candidate transaction rolled back")
                continue

            round_base = current_id
            try:
                os.replace(tmp, version_path)
            except Exception as exc:  # noqa: BLE001
                discard_file(tmp)
                val.check(f"round-commit:{rid}", False, str(exc))
                manifest["rounds"].append({"id": rid, "status": "commit_failed",
                                           "base": current_id, "reason": str(exc)})
                continue
            html = candidate_html
            doc = ndoc
            current_id = rid
            current_path = version_path
            known_version_ids.add(rid)
            committed_version_paths.add(version_path_key)
            round_hashes = {c["id"]: c["after"] for c in protection_checks if c.get("id")}
            manifest["versions"].append({
                "id": rid, "parent": round_base, "path": version_path,
                "sha256": fk.sha256(version_path), "role": "edited", "edits": applied,
                "protected_hashes": round_hashes, "protected_ok": True,
                "outside_proof": outside_proof,
            })
            manifest["rounds"].append({
                "id": rid, "status": "applied_with_failures" if failures else "applied",
                "base": round_base, "edits_applied": len(applied),
                "edits_failed": len(failures), "version": rid,
                "protection_checks": protection_checks,
            })
            all_applied.extend(applied)
        else:
            # Raster and SVG deliberately share round_base_error and the same
            # commit/rollback state machine above and below this branch.
            if any(p.get("kind") == "id" for p in protections):
                val.warn(f"raster-protected-ids:{rid}", False,
                         "raster has no SVG element ids; only protected regions are pixel-enforced")
            tmp = os.path.join(out_dir, "versions", f"_tmp_{safe_rid}{output_ext}")
            try:
                applied, failures, proof = raster_edit(current_path, tmp, rnd["edits"], regions)
            except Exception as exc:  # noqa: BLE001
                discard_file(tmp)
                manifest["rounds"].append({"id": rid, "status": "failed", "base": current_id,
                                           "reason": str(exc)})
                val.check(f"raster-edit:{rid}", False, str(exc))
                continue
            if proof.get("protected_conflicts"):
                discard_file(tmp)
                manifest["rounds"].append({"id": rid, "status": "protected_conflict",
                                           "base": current_id,
                                           "conflicts": proof["protected_conflicts"],
                                           "rolled_back": True})
                val.check(f"round-protected:{rid}", False,
                          "raster target intersects protected region; candidate rolled back")
                continue
            for failure in failures:
                record = {"round": rid, **failure}
                all_failures.append(record)
                val.check(f"edit:{rid}:{failure['edit_index']}", False, failure["reason"])
            protected_bad = (proof.get("pixels_changed_in_protected", 0) or
                             proof.get("encoded_pixels_changed_in_protected", 0))
            if protected_bad:
                discard_file(tmp)
                manifest["rounds"].append({"id": rid, "status": "protection_failed",
                                           "base": current_id, "proof": proof, "rolled_back": True})
                val.check(f"raster-protected:{rid}", False,
                          f"{protected_bad} protected pixels changed; candidate rolled back")
                continue
            if proof.get("pixels_changed_outside_target", 0):
                discard_file(tmp)
                manifest["rounds"].append({"id": rid, "status": "outside_changed",
                                           "base": current_id, "proof": proof, "rolled_back": True})
                val.check(f"raster-outside:{rid}", False,
                          f"{proof['pixels_changed_outside_target']} working pixels changed outside target")
                continue
            if not applied:
                discard_file(tmp)
                manifest["rounds"].append({"id": rid,
                                           "status": "failed" if failures else "no_edits",
                                           "base": current_id, "edits_applied": 0,
                                           "edits_failed": len(failures), "proof": proof})
                continue
            if proof.get("encoded_pixels_changed_outside_target", 0):
                val.warn(f"raster-codec:{rid}", False,
                         f"{proof['encoded_pixels_changed_outside_target']} encoded pixels outside "
                         "targets differ because of JPEG re-encoding")
            round_base = current_id
            try:
                os.replace(tmp, version_path)
            except Exception as exc:  # noqa: BLE001
                discard_file(tmp)
                val.check(f"round-commit:{rid}", False, str(exc))
                manifest["rounds"].append({"id": rid, "status": "commit_failed",
                                           "base": current_id, "reason": str(exc)})
                continue
            current_id = rid
            current_path = version_path
            known_version_ids.add(rid)
            committed_version_paths.add(version_path_key)
            manifest["versions"].append({"id": rid, "parent": round_base, "path": version_path,
                                         "sha256": fk.sha256(version_path), "role": "edited",
                                         "edits": applied, "proof": proof, "protected_ok": True})
            manifest["rounds"].append({"id": rid,
                                       "status": "applied_with_failures" if failures else "applied",
                                       "base": round_base, "edits_applied": len(applied),
                                       "edits_failed": len(failures), "version": rid,
                                       "proof": proof})
            all_applied.extend(applied)

    final_path = os.path.join(out_dir, "figure" + output_ext)
    if is_svg:
        fk.write_text(final_path, html)
        original_html = fk.read_utf8_text(base)
        opcodes = changed_opcodes(original_html, html)
        diff_lines = list(difflib.unified_diff(
            original_html.splitlines(True), html.splitlines(True),
            fromfile=os.path.basename(base), tofile="figure.svg", n=2))
        diff_text = "".join(diff_lines) if diff_lines else (
            f"--- {os.path.basename(base)}\n+++ figure.svg\n# no textual change (identity output)\n")
        change_extra = {"diff_opcodes": [
            {"tag": t, "old": [i1, i2], "new": [j1, j2]}
            for t, i1, i2, j1, j2 in opcodes],
            "summary": {"edits": len(all_applied), "edits_requested": requested_total,
                        "edits_failed_or_rejected": requested_total - len(all_applied),
                        "changed_ranges": len(opcodes), "bytes_before": len(original_html),
                        "bytes_after": len(html)}}
    else:
        shutil.copyfile(current_path, final_path)
        diff_text = ("# raster edit; unified text diff is not meaningful for binary pixels\n"
                     "# lossless and encoded pixel proofs are recorded in changes/version_manifest\n")
        change_extra = {"summary": {"edits": len(all_applied), "edits_requested": requested_total,
                                    "edits_failed_or_rejected": requested_total - len(all_applied),
                                    "raster": True, "output_format": output_kind}}
    fk.write_text(os.path.join(out_dir, "diff.patch"), diff_text)
    change_doc = {"schema": "bohrium-graphics/local-edit-changes@1",
                  "case_id": fk.case_id_of(case), "base": base,
                  "applied": all_applied, "failures": all_failures,
                  "protected_verified": not any(r.get("status") == "protection_failed"
                                                for r in manifest["rounds"]),
                  **change_extra}
    fk.write_json(os.path.join(out_dir, "changes.json"), change_doc)

    artifacts = [fk.artifact_entry(final_path, output_kind, "locally edited figure"),
                 fk.artifact_entry(os.path.join(out_dir, "changes.json"), "json"),
                 fk.artifact_entry(os.path.join(out_dir, "diff.patch"), "diff")]
    render_info = None
    if is_svg:
        try:
            render_info = fk.render_svg_to_png(final_path, os.path.join(out_dir, "figure.png"), dpi=300)
            actual = fk.png_info(os.path.join(out_dir, "figure.png"))
            render_ok = "error" not in actual and actual.get("width", 0) > 0
            val.check("render:figure.png", render_ok, str({"render": render_info, "file": actual}))
        except Exception as exc:  # noqa: BLE001
            result["uncertainty"].append(f"PNG preview failed: {exc}")
            val.check("render:figure.png", False, str(exc))
        artifacts.append(fk.artifact_entry(os.path.join(out_dir, "figure.png"), "png", "preview"))
    else:
        info = fk.png_info(final_path)
        render_info = {"renderer": "Pillow decode", "file": info}
        expected = "JPEG" if output_ext == ".jpg" else "PNG"
        val.check("raster-render", "error" not in info and info.get("format") == expected,
                  str(info))

    comparison_after = os.path.join(out_dir, "figure.png") if is_svg else final_path
    try:
        if is_svg and not os.path.isfile(comparison_after):
            raise fk.RenderError("cannot create before/after comparison without the final rendered PNG")
        comparison = create_visual_comparison(base, comparison_after, out_dir, is_svg, render_info)
        result["visual_comparison"] = {
            "before": "before.png", "comparison": "comparison.png", "report": "comparison.json",
            "pixel_diff": comparison["pixel_diff"].get("path"),
            "pixels_changed": comparison["pixel_diff"].get("pixels_changed"),
        }
        for name, kind, description in (
                ("before.png", "png", "actual base render/decode used for comparison"),
                ("comparison.png", "png", "real before/after/exact-diff contact sheet"),
                ("pixel_diff.png", "png", "source-resolution exact RGBA difference"),
                ("comparison.json", "json", "comparison provenance, dimensions and pixel counts")):
            artifacts.append(fk.artifact_entry(os.path.join(out_dir, name), kind, description))
        val.check("comparison:pixel-proof", comparison["pixel_diff"].get("comparable") is True,
                  comparison["pixel_diff"].get("reason", "exact RGBA comparison available"),
                  severity="warning" if not comparison["pixel_diff"].get("comparable") else "error")
    except Exception as exc:  # noqa: BLE001
        result["uncertainty"].append(f"Before/after comparison failed: {exc}")
        val.check("comparison:outputs", False, str(exc))
    for version in manifest["versions"]:
        artifacts.append(fk.artifact_entry(version.get("path"), output_kind,
                                           f"version {version.get('id')}"))

    edits_complete = len(all_applied) == requested_total
    val.check("required-edits", edits_complete,
              f"applied {len(all_applied)} of {requested_total} requested edit(s)")
    fk.write_json(os.path.join(out_dir, "version_manifest.json"), manifest)
    artifacts.append(fk.artifact_entry(os.path.join(out_dir, "version_manifest.json"), "json",
                                       "version lineage, parent checks and rollback evidence"))
    result["version_manifest"] = {"versions": len(manifest["versions"]), "current": current_id,
                                  "path": "version_manifest.json", "rounds": manifest["rounds"]}
    result["change_records"] = [{"at": fk.timestamp(), "action": "local_edit",
                                 "version": current_id, "edits": len(all_applied)}]
    if is_svg:
        result["uncertainty"].append("Only named element start tags/text nodes were spliced; "
                                     "committed candidates retained all other SVG characters.")
    else:
        result["uncertainty"].append("Raster editing is bounded recolouring, not object-aware SVG editing. "
                                     "Lossless and encoded pixel proofs are reported separately.")
    result["status"] = "ok" if val.ok else "partial"
    applied_rounds = sum(1 for r in manifest["rounds"] if str(r.get("status", "")).startswith("applied"))
    result["summary"] = (f"Applied {len(all_applied)} of {requested_total} requested edit(s) in "
                         f"{applied_rounds} committed round(s); current version {current_id}. "
                         f"Validation {'passed' if val.ok else 'has errors'}.")
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "rounds": len(manifest["rounds"]),
                      "versions": len(manifest["versions"]), "current": current_id,
                      "output": final_path, "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
