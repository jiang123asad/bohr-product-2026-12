"""Metadata, pixel and scale-bar helpers for the S03 fluorescence figure contract.

This module is shared by ``make_figure.py`` (the platform entry point) and the
independent validator ``validate.py``.  It contains pure parsing / arithmetic
helpers only; it never writes outputs or fabricates missing measurements.

Supported inputs (see references/method.md):
  * 16-bit grayscale multi-page TIFF, with OME-XML in tag 270, or
  * plain multi-page TIFF + same-name JSON sidecar (key lookup is
    case-insensitive), with optional page-order metadata.
"""
from __future__ import annotations

import json
import math
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

CHALLENGE_ID = "challenge-b4718418"
DEFAULT_BIT_DEPTH = 16
PIXEL_SIZE_RANGE_UM = (0.065, 0.5)
BAND_RULES = (
    ("blue", 0.0, 490.0, (0.0, 0.0, 1.0)),
    ("green", 490.0, 560.0, (0.0, 1.0, 0.0)),
    ("magenta", 560.0, 640.0, (1.0, 0.0, 1.0)),
    ("gray-white", 640.0, float("inf"), (1.0, 1.0, 1.0)),
)


# --------------------------------------------------------------------------- #
# tiny generic helpers
# --------------------------------------------------------------------------- #
def local_name(tag) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in str(tag) else str(tag)


def to_float(value, default=None):
    if value is None:
        return default
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        try:
            v = float(value)
        except (TypeError, ValueError):
            return default
        return v if math.isfinite(v) else default
    s = str(value).strip().replace(",", "")
    if not s:
        return default
    m = re.match(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", s)
    if not m:
        return default
    try:
        v = float(m.group(0))
    except ValueError:
        return default
    return v if math.isfinite(v) else default


def norm_name(name) -> str:
    return re.sub(r"\s+", " ", str(name or "").strip()).casefold()


def clean_text(value) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def normalize_unit(unit) -> dict:
    """Return {'factor_to_um', 'canonical', 'recognized', 'raw'}."""
    raw = "" if unit is None else str(unit)
    s = raw.strip().lower()
    for token in ("&#181;", "&#x00b5;", "&#xb5;", "&micro;"):
        s = s.replace(token, "µ")
    s = s.replace("μ", "µ")  # Greek mu -> micro sign
    s = s.replace(" ", "")
    if s in ("nm", "nanometer", "nanometre", "nanometers", "nanometres"):
        return {"factor_to_um": 1e-3, "canonical": "nm", "recognized": True, "raw": raw}
    if s in ("µm", "um", "micron", "microns", "micrometer", "micrometre", "micrometers"):
        return {"factor_to_um": 1.0, "canonical": "µm", "recognized": True, "raw": raw}
    if s in ("mm", "millimeter", "millimetre", "millimeters"):
        return {"factor_to_um": 1e3, "canonical": "mm", "recognized": True, "raw": raw}
    if s in ("cm", "centimeter", "centimetre"):
        return {"factor_to_um": 1e4, "canonical": "cm", "recognized": True, "raw": raw}
    return {"factor_to_um": None, "canonical": s or "unknown", "recognized": False, "raw": raw}


def ci_get(obj, *names, default=None):
    """Case-insensitive lookup on a dict."""
    if not isinstance(obj, dict):
        return default
    low = {str(k).lower(): v for k, v in obj.items()}
    for name in names:
        key = str(name).lower()
        if key in low:
            return low[key]
    return default


def find_nested(obj, names, depth=0, max_depth=4):
    """Find the first value for any key in ``names`` anywhere in nested dicts."""
    if depth > max_depth or not isinstance(obj, dict):
        return None
    low = {str(k).lower(): v for k, v in obj.items()}
    for name in names:
        key = str(name).lower()
        if key in low and low[key] is not None:
            return low[key]
    for value in obj.values():
        if isinstance(value, dict):
            hit = find_nested(value, names, depth + 1, max_depth)
            if hit is not None:
                return hit
    return None


def flatten_meta(obj) -> dict:
    """Flatten lower-cased scalar keys from common nested metadata containers."""
    out = {}

    def visit(node, depth):
        if depth > 4 or not isinstance(node, dict):
            return
        for k, v in node.items():
            lk = str(k).lower()
            if not isinstance(v, (dict, list)) and lk not in out:
                out[lk] = v
        for k, v in node.items():
            if isinstance(v, dict) and str(k).lower() in (
                    "pixels", "image", "ome", "metadata", "tiff", "info",
                    "imageinfo", "image_info", "properties", "attributes"):
                visit(v, depth + 1)

    visit(obj, 0)
    return out


# --------------------------------------------------------------------------- #
# TIFF / OME / JSON metadata parsing
# --------------------------------------------------------------------------- #
def load_tiff_pages(path):
    """Read a multi-page TIFF with Pillow only (no tifffile).

    Returns (pages, info).  Each page is a 2-D numpy array (or 3-D for RGB).
    Raises on unreadable files; callers record the error honestly.
    """
    import numpy as np
    from PIL import Image

    pages = []
    info = {"page_count": 0, "mode": None, "dtype": None, "path": str(path)}
    with Image.open(path) as im:
        n = int(getattr(im, "n_frames", 1) or 1)
        info["page_count"] = n
        info["mode"] = im.mode
        info["format"] = im.format
        try:
            tag = im.tag_v2.get(270) if hasattr(im, "tag_v2") else None
        except Exception:  # noqa: BLE001
            tag = None
        if isinstance(tag, bytes):
            tag = tag.decode("utf-8", "ignore")
        info["image_description"] = tag
        for idx in range(n):
            im.seek(idx)
            arr = np.asarray(im)
            if arr.ndim == 3:
                if arr.shape[2] >= 3:
                    arr = arr[:, :, :3].mean(axis=2)
                else:
                    arr = arr[:, :, 0]
            pages.append(arr)
    if pages:
        info["dtype"] = str(pages[0].dtype)
    return pages, info


def _parse_emission_nm(value, unit="nm"):
    if value is None:
        return None
    v = to_float(value)
    if v is None:
        return None
    u = normalize_unit(unit or "nm")
    if u["recognized"] and u["canonical"] == "µm":
        v *= 1000.0
    elif u["recognized"] and u["canonical"] == "mm":
        v *= 1e6
    return v


def _parse_channels_elements(elements):
    channels = []
    for idx, ch in enumerate(elements):
        name = clean_text(ch.get("Name")) or clean_text(ch.get("ID")) or f"Channel {idx + 1}"
        emission = _parse_emission_nm(ch.get("EmissionWavelength"),
                                      ch.get("EmissionWavelengthUnit") or "nm")
        color = ch.get("Color")
        hexcol = None
        if color is not None:
            try:
                c = int(str(color))
                hexcol = "#%06x" % (c & 0xFFFFFF)
            except (TypeError, ValueError):
                hexcol = None
        channels.append({
            "name": name,
            "emission_nm": emission,
            "color": hexcol,
            "index": idx,
        })
    return channels


def read_ome_meta(tiff_path, image_description=None, n_pages=None):
    """Parse OME-XML from TIFF tag 270 (or the supplied description)."""
    out = {
        "present": False, "error": None, "channels": [],
        "pixel_size": None, "pixel_size_unit": "µm", "bit_depth": None,
        "page_to_channel": [], "size_c": None, "size_z": None, "size_t": None,
    }
    desc = image_description
    if desc is None:
        try:
            from PIL import Image
            with Image.open(tiff_path) as im:
                desc = im.tag_v2.get(270) if hasattr(im, "tag_v2") else None
        except Exception as exc:  # noqa: BLE001
            out["error"] = str(exc)
            return out
    if isinstance(desc, bytes):
        desc = desc.decode("utf-8", "ignore")
    if not desc or not str(desc).strip():
        return out
    text = str(desc)
    if "Pixels" not in text and "OME" not in text:
        return out
    # XML only predefines a few entities; tolerate common micro-sign variants.
    for token in ("&micro;", "&#micro;"):
        text = text.replace(token, "&#181;")
    try:
        root = ET.fromstring(text)
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"OME-XML parse failed: {exc}"
        return out
    pixels = None
    for el in root.iter():
        if local_name(el.tag) == "Pixels":
            pixels = el
            break
    if pixels is None:
        return out
    out["present"] = True
    attrs = pixels.attrib
    px = to_float(attrs.get("PhysicalSizeX"))
    if px is not None:
        out["pixel_size"] = px
        out["pixel_size_unit"] = attrs.get("PhysicalSizeXUnit") or "µm"
    bits = to_float(attrs.get("SignificantBits"))
    if bits is not None and bits > 0:
        out["bit_depth"] = int(round(bits))
    out["size_c"] = to_float(attrs.get("SizeC"))
    out["size_z"] = to_float(attrs.get("SizeZ"))
    out["size_t"] = to_float(attrs.get("SizeT"))
    ch_els = [el for el in list(pixels) if local_name(el.tag) == "Channel"]
    if not ch_els:
        ch_els = [el for el in pixels.iter() if local_name(el.tag) == "Channel"]
    out["channels"] = _parse_channels_elements(ch_els)
    # TiffData maps IFD page order -> channel index (FirstC).
    tiffdata = [el for el in pixels.iter() if local_name(el.tag) == "TiffData"]
    mapping = []
    for td in tiffdata:
        first_c = to_float(td.get("FirstC"), 0.0) or 0.0
        plane_count = to_float(td.get("PlaneCount"), 1.0) or 1.0
        try:
            fc = int(round(first_c))
            pc = int(round(plane_count))
        except (TypeError, ValueError):
            continue
        if pc < 1:
            pc = 1
        mapping.extend([fc] * pc)
    if mapping and (n_pages is None or len(mapping) >= n_pages):
        out["page_to_channel"] = mapping[:n_pages] if n_pages else mapping
    elif mapping and n_pages and len(mapping) < n_pages:
        out["page_to_channel"] = mapping
    return out


def find_sidecar_json(tiff_path):
    """Locate the same-name JSON sidecar after stripping .ome/.tif suffixes."""
    p = Path(tiff_path)
    parent = p.parent
    if not parent.is_dir():
        return None
    names = []
    base = p.name
    # repeatedly strip .ome / .tif / .tiff (case-insensitive)
    changed = True
    while changed:
        changed = False
        low = base.lower()
        for suf in (".ome", ".tif", ".tiff"):
            if low.endswith(suf):
                base = base[:-len(suf)]
                changed = True
                low = base.lower()
                break
    names.append(base + ".json")
    # also the plain stem (e.g. ctrl.ome.tif -> ctrl.ome.json)
    stem = p.stem
    names.append(stem + ".json")
    names.append(p.name + ".json")
    seen = set()
    existing = {f.name.lower(): f for f in parent.iterdir() if f.is_file()}
    for name in names:
        low = name.lower()
        if low in seen:
            continue
        seen.add(low)
        if low in existing:
            return str(existing[low])
    return None


def read_json_meta(json_path):
    """Parse a text sidecar JSON with case-insensitive key lookup."""
    out = {
        "present": False, "error": None, "channels": [], "page_channels": [],
        "pixel_size": None, "pixel_size_unit": None, "bit_depth": None,
        "path": str(json_path) if json_path else None,
    }
    if not json_path or not os.path.isfile(json_path):
        return out
    try:
        with open(json_path, "r", encoding="utf-8-sig") as fh:
            obj = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"JSON parse failed: {exc}"
        return out
    if not isinstance(obj, dict):
        out["error"] = "JSON sidecar is not an object"
        return out
    out["present"] = True
    flat = flatten_meta(obj)
    px = ci_get(flat, "PhysicalSizeX", "physicalsizex", "physical_size_x",
                "pixel_size_um", "pixel_size", "pixel_size_x", "physical_size")
    if px is not None:
        out["pixel_size"] = to_float(px)
    unit = ci_get(flat, "PhysicalSizeXUnit", "physicalsizexunit",
                  "pixel_size_unit", "physical_size_x_unit", "unit")
    out["pixel_size_unit"] = unit
    bits = ci_get(flat, "SignificantBits", "significantbits", "bit_depth",
                  "bitdepth", "bits")
    if bits is not None:
        b = to_float(bits)
        if b is not None and b > 0:
            out["bit_depth"] = int(round(b))

    raw = find_nested(obj, ("Channels", "channel", "channels_list", "channel_info"))
    if isinstance(raw, dict):
        items = []
        for k, v in raw.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("Name", k)
            else:
                item = {"Name": k}
            items.append(item)
        raw = items
    if isinstance(raw, list):
        for idx, item in enumerate(raw):
            if isinstance(item, str):
                item = {"Name": item}
            if not isinstance(item, dict):
                continue
            name = clean_text(ci_get(item, "Name", "channel_name", "name",
                                     "channel", "label") or f"Channel {idx + 1}")
            emission_raw = ci_get(item, "EmissionWavelength", "emission_wavelength",
                                  "emission", "wavelength_nm", "wavelength")
            emission_unit = ci_get(item, "EmissionWavelengthUnit",
                                   "emission_wavelength_unit") or "nm"
            emission = _parse_emission_nm(emission_raw, emission_unit)
            page = ci_get(item, "PageIndex", "Page", "page", "IFD", "ifd")
            page_idx = None
            if page is not None:
                pnum = to_float(page)
                if pnum is not None and abs(pnum - round(pnum)) < 1e-6:
                    page_idx = int(round(pnum))
            color = ci_get(item, "Color", "color", "hex", "lut")
            out["channels"].append({
                "name": name,
                "emission_nm": emission,
                "color": color if isinstance(color, str) else None,
                "index": idx,
                "page_index": page_idx,
            })

    page_order = find_nested(obj, ("PageChannels", "page_channels", "PageOrder",
                                   "page_order", "page_channel_names",
                                   "channel_order"))
    if isinstance(page_order, list):
        out["page_channels"] = page_order
    return out


def _resolve_page_index(channel, idx, n_pages):
    page = channel.get("page_index")
    if page is not None and 0 <= int(page) < n_pages:
        return int(page)
    return None


def load_sample(tiff_path, display_name=None):
    """Parse one sample (TIFF pages + metadata) with diagnostics.

    Returns a dict with:
      exists, error, pages, width_px, height_px, pixel_size_um,
      pixel_size_raw, pixel_size_unit, bit_depth, bit_depth_source,
      channels [{name, emission_nm, page_index, color}],
      metadata_source, sidecar, anomalies, uncertainties, missing.
    """
    result = {
        "file": str(tiff_path) if tiff_path else None,
        "name": display_name,
        "exists": False,
        "error": None,
        "pages": [],
        "page_count": 0,
        "width_px": None,
        "height_px": None,
        "pixel_size_um": None,
        "pixel_size_raw": None,
        "pixel_size_unit": None,
        "bit_depth": DEFAULT_BIT_DEPTH,
        "bit_depth_source": "default",
        "bit_depth_declared": None,
        "channels": [],
        "metadata_source": "none",
        "sidecar": None,
        "anomalies": [],
        "uncertainties": [],
        "missing": [],
    }
    if not tiff_path or not os.path.isfile(tiff_path):
        result["error"] = "image file not found"
        result["missing"].append("image_file")
        result["anomalies"].append({
            "code": "image_file_missing",
            "detail": f"image file not found: {tiff_path}",
        })
        return result
    try:
        pages, tinfo = load_tiff_pages(tiff_path)
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"image unreadable: {exc}"
        result["anomalies"].append({
            "code": "image_unreadable",
            "detail": f"{tiff_path}: {exc}",
        })
        return result
    if not pages:
        result["error"] = "image has no frames"
        result["anomalies"].append({"code": "image_empty", "detail": str(tiff_path)})
        return result
    result["exists"] = True
    result["pages"] = pages
    result["page_count"] = len(pages)
    if pages[0].ndim == 2:
        result["height_px"], result["width_px"] = int(pages[0].shape[0]), int(pages[0].shape[1])
    else:
        result["height_px"], result["width_px"] = int(pages[0].shape[0]), int(pages[0].shape[1])

    ome = read_ome_meta(tiff_path, tinfo.get("image_description"), len(pages))
    sidecar = find_sidecar_json(tiff_path)
    jmeta = read_json_meta(sidecar)
    result["sidecar"] = sidecar

    # ---- channels ---------------------------------------------------------
    ome_ch = list(ome.get("channels") or [])
    js_ch = list(jmeta.get("channels") or [])
    if ome_ch and js_ch:
        jmap = {norm_name(c["name"]): c for c in js_ch}
        for c in ome_ch:
            jc = jmap.get(norm_name(c["name"]))
            if jc:
                if c.get("emission_nm") is None and jc.get("emission_nm") is not None:
                    c["emission_nm"] = jc["emission_nm"]
                if not c.get("color") and jc.get("color"):
                    c["color"] = jc.get("color")
    meta_ch = ome_ch or js_ch
    if meta_ch:
        result["metadata_source"] = "ome-xml" if ome_ch else "json-sidecar"
    if ome.get("error"):
        result["uncertainties"].append({
            "code": "ome_xml_unparsed",
            "detail": ome["error"],
        })
    if jmeta.get("error") and not meta_ch:
        result["anomalies"].append({
            "code": "sidecar_json_unparsed",
            "detail": jmeta["error"],
        })
        result["missing"].append("channel_metadata")
    if not meta_ch:
        meta_ch = [{
            "name": f"Channel {i + 1}",
            "emission_nm": None,
            "color": None,
            "index": i,
            "page_index": None,
        } for i in range(len(pages))]
        result["anomalies"].append({
            "code": "channel_metadata_missing",
            "detail": "no Channel metadata; page order used as channel order",
        })
        result["missing"].append("channel_metadata")

    # Normalise names and duplicate names.
    used = {}
    seen = set()
    for idx, c in enumerate(meta_ch):
        name = clean_text(c.get("name")) or f"Channel {idx + 1}"
        key = norm_name(name)
        if key in seen:
            base = name
            k = 2
            while norm_name(f"{base} ({k})") in seen:
                k += 1
            name = f"{base} ({k})"
            key = norm_name(name)
            result["anomalies"].append({
                "code": "duplicate_channel_name",
                "detail": f"duplicate channel name {base!r} renamed to {name!r}",
            })
        seen.add(key)
        c["name"] = name
        c["index"] = idx
        used[key] = c

    # ---- page -> channel mapping -----------------------------------------
    n_pages = len(pages)
    n_ch = len(meta_ch)
    name_to_page = {}
    if ome.get("page_to_channel"):
        mapping = ome["page_to_channel"]
        for ch_idx in range(n_ch):
            for p, mapped_c in enumerate(mapping):
                if int(mapped_c) == ch_idx and p < n_pages:
                    name_to_page[ch_idx] = p
                    break
    if not name_to_page and jmeta.get("page_channels"):
        po = jmeta["page_channels"]
        for p, token in enumerate(po[:n_pages]):
            if isinstance(token, str):
                key = norm_name(token)
                for idx, c in enumerate(meta_ch):
                    if norm_name(c["name"]) == key and idx not in name_to_page:
                        name_to_page[idx] = p
            elif isinstance(token, (int, float)):
                idx = int(token)
                if 0 <= idx < n_ch and idx not in name_to_page:
                    name_to_page[idx] = p
    if not name_to_page and all(c.get("page_index") is not None for c in meta_ch):
        for idx, c in enumerate(meta_ch):
            if _resolve_page_index(c, idx, n_pages) is not None:
                name_to_page[idx] = int(c["page_index"])
    if not name_to_page:
        if n_ch == n_pages:
            name_to_page = {i: i for i in range(n_ch)}
        elif n_ch < n_pages:
            # first n_ch pages map to metadata channels; extra pages ignored.
            name_to_page = {i: i for i in range(n_ch)}
            result["anomalies"].append({
                "code": "extra_pages_ignored",
                "detail": f"{n_pages} TIFF pages but only {n_ch} metadata channels; extra pages ignored",
            })
        else:
            name_to_page = {i: i for i in range(min(n_pages, n_ch))}
            result["anomalies"].append({
                "code": "missing_pages_for_channels",
                "detail": f"{n_pages} TIFF pages but {n_ch} metadata channels",
            })
            result["missing"].append("channel_pages")

    channels = []
    for idx, c in enumerate(meta_ch):
        page_idx = name_to_page.get(idx)
        if page_idx is None or page_idx >= n_pages:
            result["anomalies"].append({
                "code": "channel_page_missing",
                "detail": f"no TIFF page mapped to channel {c['name']!r}",
            })
            page_idx = None
        channels.append({
            "name": c["name"],
            "emission_nm": c.get("emission_nm"),
            "page_index": page_idx,
            "color": c.get("color"),
            "index": idx,
        })
    result["channels"] = channels

    # ---- physical pixel size ---------------------------------------------
    px_raw = None
    px_unit_raw = None
    px_source = None
    if ome.get("pixel_size") is not None:
        px_raw, px_unit_raw = ome["pixel_size"], ome.get("pixel_size_unit") or "µm"
        px_source = "ome-xml"
    if jmeta.get("pixel_size") is not None:
        if px_raw is None:
            px_raw, px_unit_raw = jmeta["pixel_size"], jmeta.get("pixel_size_unit") or "µm"
            px_source = "json-sidecar"
        else:
            ou = normalize_unit(px_unit_raw)
            ju = normalize_unit(jmeta.get("pixel_size_unit") or "µm")
            if ou["recognized"] and ju["recognized"]:
                ov = float(px_raw) * ou["factor_to_um"]
                jv = float(jmeta["pixel_size"]) * ju["factor_to_um"]
                if abs(ov - jv) > max(1e-9, 1e-6 * max(abs(ov), abs(jv))):
                    result["anomalies"].append({
                        "code": "pixel_size_conflict",
                        "detail": f"OME {ov} um vs JSON {jv} um; OME-XML kept",
                    })
    if px_raw is None:
        result["missing"].append("pixel_size")
        result["anomalies"].append({
            "code": "pixel_size_missing",
            "detail": "PhysicalSizeX absent in OME-XML and JSON sidecar",
        })
    else:
        unit_info = normalize_unit(px_unit_raw if px_unit_raw is not None else "µm")
        if not unit_info["recognized"]:
            result["anomalies"].append({
                "code": "unknown_pixel_size_unit",
                "detail": f"unrecognised unit {unit_info['raw']!r}; assumed µm",
            })
            result["uncertainties"].append({
                "code": "pixel_size_unit_assumed_um",
                "detail": f"unit {unit_info['raw']!r} not recognised; assumed µm",
            })
            factor = 1.0
            unit_info["canonical"] = "µm(assumed)"
        else:
            factor = unit_info["factor_to_um"]
        px_um = float(px_raw) * factor
        if px_um <= 0:
            result["anomalies"].append({
                "code": "pixel_size_nonpositive",
                "detail": f"PhysicalSizeX={px_raw} ({px_unit_raw})",
            })
            result["missing"].append("pixel_size")
        else:
            result["pixel_size_um"] = px_um
            result["pixel_size_raw"] = float(px_raw)
            result["pixel_size_unit"] = unit_info["canonical"]
            lo, hi = PIXEL_SIZE_RANGE_UM
            if not (lo - 1e-12 <= px_um <= hi + 1e-12):
                result["anomalies"].append({
                    "code": "pixel_size_out_of_range",
                    "detail": f"{px_um:g} µm outside documented {lo}-{hi} µm",
                })
            if px_source:
                result["pixel_size_source"] = px_source

    # ---- bit depth --------------------------------------------------------
    if ome.get("bit_depth"):
        result["bit_depth"] = int(ome["bit_depth"])
        result["bit_depth_source"] = "ome-xml"
        result["bit_depth_declared"] = int(ome["bit_depth"])
    elif jmeta.get("bit_depth"):
        result["bit_depth"] = int(jmeta["bit_depth"])
        result["bit_depth_source"] = "json-sidecar"
        result["bit_depth_declared"] = int(jmeta["bit_depth"])
    else:
        result["bit_depth"] = DEFAULT_BIT_DEPTH
        result["bit_depth_source"] = "default"
        result["bit_depth_declared"] = None

    # sanity: pixel values vs declared bit depth (do not clamp).
    if pages and result["bit_depth"]:
        max_val = max(float(p.max()) for p in pages if p.size)
        max_allowed = (2 ** int(result["bit_depth"])) - 1
        if max_val > max_allowed:
            result["anomalies"].append({
                "code": "pixel_values_exceed_bit_depth",
                "detail": f"max pixel {max_val:g} > 2^{result['bit_depth']}-1 ({max_allowed})",
            })
    return result


# --------------------------------------------------------------------------- #
# channels, bands, display ranges
# --------------------------------------------------------------------------- #
def band_for_wavelength(emission_nm):
    """Return {'band', 'rgb', 'rule'} per the challenge wavelength table.

    Boundaries are half-open: <490 blue, [490,560) green, [560,640) magenta,
    >=640 gray-white.  560.0 belongs to magenta to avoid overlapping rules.
    """
    if emission_nm is None:
        return {"band": "unknown", "rgb": (1.0, 1.0, 1.0),
                "rule": "wavelength missing; gray-white fallback"}
    wl = float(emission_nm)
    if wl < 490.0:
        return {"band": "blue", "rgb": (0.0, 0.0, 1.0), "rule": "<490 nm -> blue (0,0,1)"}
    if wl < 560.0:
        return {"band": "green", "rgb": (0.0, 1.0, 0.0), "rule": "490-560 nm -> green (0,1,0)"}
    if wl < 640.0:
        return {"band": "magenta", "rgb": (1.0, 0.0, 1.0), "rule": "560-640 nm -> magenta (1,0,1)"}
    return {"band": "gray-white", "rgb": (1.0, 1.0, 1.0), "rule": ">=640 nm -> gray-white (1,1,1)"}


def display_range_stats(arrays):
    """Combined-pixel statistics used to derive and verify a shared range."""
    import numpy as np

    valid = [np.asarray(a).ravel() for a in arrays if a is not None and np.asarray(a).size > 0]
    if not valid:
        return None
    combined = np.concatenate(valid)
    if combined.dtype.kind in "iu":
        combined = combined.astype(np.float64, copy=False)
    p05, median, p99, p995 = np.percentile(combined, [0.5, 50.0, 99.0, 99.5])
    return {
        "n_pixels": int(combined.size),
        "min": float(combined.min()),
        "max": float(combined.max()),
        "p0_5": float(p05),
        "median": float(median),
        "p99": float(p99),
        "p99_5": float(p995),
    }


def choose_display_range(stats):
    """Derive integer [display_min, display_max] satisfying the contract.

    Guarantees display_min <= combined median and display_max >= combined p99,
    using 0.5/99.5 percentiles (floored/ceiled) so rounding cannot break it.
    """
    if not stats:
        return 0, 1
    lo = int(math.floor(stats["p0_5"]))
    hi = int(math.ceil(stats["p99_5"]))
    lo = min(lo, int(math.floor(stats["median"])))
    hi = max(hi, int(math.ceil(stats["p99"])))
    if hi <= lo:
        # degenerate channel (constant or nearly constant): cover the data
        lo = min(lo, int(math.floor(stats["min"])))
        hi = max(hi, int(math.ceil(stats["max"])))
    if hi <= lo:
        hi = lo + 1
    return lo, hi


def verify_display_range(stats, display_min, display_max):
    """Return dict of contract checks for a shared display range."""
    if not stats:
        return {"ok": False, "reason": "no pixels"}
    checks = {
        "min_le_median": float(display_min) <= stats["median"] + 1e-9,
        "max_ge_p99": float(display_max) >= stats["p99"] - 1e-9,
        "min_lt_max": float(display_max) > float(display_min),
    }
    return {"ok": all(checks.values()), "checks": checks,
            "median": stats["median"], "p99": stats["p99"],
            "display_min": display_min, "display_max": display_max}


def normalize_gray(arr, display_min, display_max):
    """Linear mapping of raw grayscale values to [0, 1] float32."""
    import numpy as np
    a = np.asarray(arr, dtype=np.float32)
    span = float(display_max) - float(display_min)
    if span <= 0:
        return np.zeros_like(a, dtype=np.float32)
    return np.clip((a - float(display_min)) / span, 0.0, 1.0)


def merge_rgb(channel_arrays, ranges, bands):
    """Additively compose RGB from normalized channels and band colours."""
    import numpy as np
    h, w = channel_arrays[0].shape[:2]
    out = np.zeros((h, w, 3), dtype=np.float32)
    for arr, (lo, hi), band in zip(channel_arrays, ranges, bands):
        norm = normalize_gray(arr, lo, hi)
        rgb = np.asarray(band["rgb"], dtype=np.float32)
        out += norm[..., None] * rgb[None, None, :]
    return np.clip(out, 0.0, 1.0)


# --------------------------------------------------------------------------- #
# scale bars
# --------------------------------------------------------------------------- #
def nice_length_ok(value_in_unit):
    """True when value is 1, 2 or 5 times a power of ten (float tolerant)."""
    v = to_float(value_in_unit)
    if v is None or v <= 0:
        return False
    exp = math.floor(math.log10(v))
    mant = v / (10.0 ** exp)
    return any(abs(mant - m) <= 1e-6 * max(1.0, mant) for m in (1.0, 2.0, 5.0)) or \
        any(abs(mant - m) <= 1e-6 * max(1.0, mant) for m in (10.0,))


def format_bar_label(length_um):
    """Format a 1/2/5 * 10^n length in µm (>=1) or nm (<1)."""
    length_um = float(length_um)
    if length_um >= 1.0:
        v = round(length_um, 9)
        if abs(v - round(v)) < 1e-9:
            return f"{int(round(v))} µm"
        return f"{v:g} µm"
    nm = round(length_um * 1000.0, 9)
    if abs(nm - round(nm)) < 1e-9:
        return f"{int(round(nm))} nm"
    return f"{nm:g} nm"


def choose_bar(width_px, pixel_size_um, target_fraction=0.2,
               frac_min=0.08, frac_max=0.40):
    """Choose a 1/2/5 x 10^n physical length inside the 8%-40% width rule."""
    fov_um = float(width_px) * float(pixel_size_um)
    if fov_um <= 0:
        return None
    exp0 = int(math.floor(math.log10(fov_um)))
    best = None
    for e in range(exp0 - 3, exp0 + 4):
        for m in (1, 2, 5):
            length_um = m * (10.0 ** e)
            frac = length_um / fov_um
            if frac < frac_min - 1e-12 or frac > frac_max + 1e-12:
                continue
            score = abs(math.log(frac / target_fraction))
            # prefer the candidate closest to 20%, tie -> larger fraction
            if best is None or score < best[0] - 1e-12 or (
                    abs(score - best[0]) <= 1e-12 and frac > best[1]):
                best = (score, frac, length_um)
    if best is None:
        # defensive fallback: nearest decade multiple
        length_um = (10.0 ** exp0) * 1.0
        frac = length_um / fov_um
        best = (0.0, frac, length_um)
    _, frac, length_um = best
    length_um = round(length_um, 12)
    length_nm = length_um * 1000.0
    pixels = length_um / float(pixel_size_um)
    exact_fraction = pixels / float(width_px)
    label = format_bar_label(length_um)
    return {
        "length_um": length_um,
        "length_nm": length_nm,
        "pixels": pixels,
        "fraction_of_width": exact_fraction,
        "label": label,
        "unit": "nm" if length_um < 1.0 else "µm",
        "nice_length": nice_length_ok(length_nm if length_um < 1.0 else length_um),
    }


BAR_LABEL_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(µm|μm|nm)\s*$")


def parse_bar_label(text):
    """Parse '5 µm' / '500 nm' -> {'value', 'unit', 'value_um'} or None."""
    if text is None:
        return None
    m = BAR_LABEL_RE.match(str(text))
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    if unit in ("µm", "μm"):
        unit = "µm"
        val_um = val
    else:
        val_um = val / 1000.0
    return {"value": val, "unit": unit, "value_um": val_um}


# --------------------------------------------------------------------------- #
# gid helpers
# --------------------------------------------------------------------------- #
def expected_gids(n_samples, n_channels, with_merge, with_scale=True):
    """Return the required gid set for a figure layout."""
    gids = []
    for i in range(1, n_samples + 1):
        for k in range(1, n_channels + 1):
            gids.append(f"img-{i}-{k}")
        if with_merge:
            gids.append(f"merge-{i}")
        gids.append(f"name-{i}")
        if with_scale:
            gids.append(f"scalebar-{i}")
            gids.append(f"scalelabel-{i}")
    for k in range(1, n_channels + 1):
        gids.append(f"chlabel-{k}")
    if with_merge:
        gids.append("chlabel-merge")
    return gids
