"""Assemble an ordered bilingual markdown deliverable from aligned segments and QA flags."""
import json
import re

_SPACE_RE = re.compile(r"\s+")
_UNTRANSLATED_KINDS = ("missing_target", "empty_target")


def _text(v):
    return "" if v is None else str(v)


def _one_line(s):
    return _SPACE_RE.sub(" ", s).strip()


def _fmt_val(v):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        if not v:
            return "无"
        return "、".join(_fmt_val(x) for x in v)
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return str(v)


def _segments(d):
    segs = d.get("segments")
    if segs is None:
        segs = []
    if not isinstance(segs, list):
        raise ValueError("segments must be a list")
    out = []
    for i, s in enumerate(segs):
        if not isinstance(s, dict):
            raise ValueError("segments[%d] must be an object" % i)
        sid = s.get("id")
        if sid is None or str(sid).strip() == "":
            sid = "S%d" % (i + 1)
        src = s.get("src", s.get("source", ""))
        tgt = s.get("tgt", s.get("target", s.get("translation", "")))
        out.append({
            "id": str(sid),
            "section": str(s.get("section") or "unknown"),
            "src": _text(src),
            "tgt": _text(tgt),
            "basis": _text(s.get("basis", "")),
        })
    return out


def _glossary(d):
    g = d.get("glossary")
    if g is None:
        g = {}
    if not isinstance(g, dict):
        raise ValueError("glossary must be an object mapping English term to Chinese translation")
    items = []
    for k, v in g.items():
        if isinstance(v, dict):
            zh = v.get("zh", v.get("translation", ""))
        else:
            zh = v
        items.append((str(k), "" if zh is None else str(zh)))
    return items


def _collect(flags):
    if flags is None:
        flags = {}
    if not isinstance(flags, dict):
        raise ValueError("flags must be an object")
    entries = []

    def add(source, bucket, it):
        if not isinstance(it, dict):
            return
        sid = it.get("id", it.get("assigned"))
        entries.append({
            "source": source,
            "bucket": bucket,
            "id": None if sid is None or str(sid).strip() == "" else str(sid),
            "kind": str(it.get("kind") or "issue"),
            "section": it.get("section"),
            "level": it.get("level"),
            "item": it,
        })

    tl = flags.get("term_lock")
    if tl is not None:
        if not isinstance(tl, dict):
            raise ValueError("flags.term_lock must be an object")
        for bucket in ("violations", "input_issues"):
            for it in tl.get(bucket) or []:
                add("term_lock", bucket, it)
    pa = flags.get("parity")
    if pa is not None:
        if not isinstance(pa, dict):
            raise ValueError("flags.parity must be an object")
        for bucket in ("issues", "review"):
            for it in pa.get(bucket) or []:
                add("parity", bucket, it)
    return entries


def _check_line(e, seg_section):
    sid = e["id"] if e["id"] is not None else "—"
    sec = e["section"] or seg_section
    label = "%s · %s · %s" % (e["source"], e["bucket"], e["kind"])
    if e.get("level") is not None:
        label += "（%s）" % _fmt_val(e["level"])
    parts = []
    for k, v in e["item"].items():
        if k in ("kind", "id", "section", "level"):
            continue
        parts.append("%s=%s" % (k, _fmt_val(v)))
    line = "- [%s]" % sid
    if sec:
        line += "（%s）" % sec
    line += " " + label
    if parts:
        line += "：" + "；".join(parts)
    return line


def run(d):
    if not isinstance(d, dict):
        raise ValueError("input must be a JSON object")
    segs = _segments(d)
    glossary = _glossary(d)
    entries = _collect(d.get("flags"))

    seg_section = {}
    for s in segs:
        seg_section.setdefault(s["id"], s["section"])
    by_id = {}
    for e in entries:
        if e["id"] is not None:
            by_id.setdefault(e["id"], []).append(e)

    lines = ["# 双语对照", "", "说明：按 segments 顺序逐段对照；未译段标注原因，文末为待人工确认清单。", ""]
    translated = 0
    untranslated = 0
    for s in segs:
        lines.append("## [%s]（%s）" % (s["id"], s["section"]))
        src = _one_line(s["src"])
        lines.append("原文：" + (src if src else "（空）"))
        tgt = _one_line(s["tgt"])
        if tgt:
            translated += 1
            lines.append("译文：" + tgt)
        else:
            untranslated += 1
            reasons = ["缺 tgt"]
            for e in by_id.get(s["id"], []):
                if e["kind"] in _UNTRANSLATED_KINDS:
                    tag = "flags 标记 %s.%s.%s" % (e["source"], e["bucket"], e["kind"])
                    if tag not in reasons:
                        reasons.append(tag)
            lines.append("未译：" + "；".join(reasons))
        basis = _one_line(s["basis"])
        if basis:
            lines.append("依据：" + basis)
        lines.append("")

    lines.append("## 锁定术语表")
    if glossary:
        for en, zh in glossary:
            lines.append("- %s → %s" % (en, zh if zh.strip() else "（空）"))
    else:
        lines.append("（无）")
    lines.append("")

    lines.append("## 待人工确认")
    checklist = []
    ordered = []
    seen = set()
    for s in segs:
        for e in by_id.get(s["id"], []):
            if id(e) not in seen:
                seen.add(id(e))
                ordered.append(e)
    leftovers = []
    for e in entries:
        if id(e) not in seen:
            seen.add(id(e))
            leftovers.append(e)
    for e in ordered + leftovers:
        checklist.append(_check_line(e, seg_section.get(e["id"])))
    if checklist:
        lines.extend(checklist)
    else:
        lines.append("（无）")

    flagged_ids = []
    for e in ordered:
        if e["id"] not in flagged_ids:
            flagged_ids.append(e["id"])
    summary = {
        "segments": len(segs),
        "translated": translated,
        "untranslated": untranslated,
        "flagged": len(flagged_ids),
    }
    return {"markdown": "\n".join(lines) + "\n", "summary": summary}


if __name__ == "__main__":
    import sys
    from pathlib import Path

    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(payload), ensure_ascii=False, indent=2, allow_nan=False))
