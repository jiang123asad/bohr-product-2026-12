from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape

from deck_probe import run

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"

REL_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
REL_NOTES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
REL_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"

GROUP = (
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
    '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
    '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
)


def paragraph(text):
    if not text:
        return '<a:p><a:endParaRPr lang="en-US"/></a:p>'
    return (
        '<a:p><a:r><a:rPr lang="en-US"/><a:t>'
        + escape(text)
        + "</a:t></a:r></a:p>"
    )


def title_shape(text):
    return (
        "<p:sp><p:nvSpPr><p:cNvPr id=\"2\" name=\"Title 1\"/>"
        "<p:cNvSpPr><a:spLocks noGrp=\"1\"/></p:cNvSpPr>"
        "<p:nvPr><p:ph type=\"title\"/></p:nvPr></p:nvSpPr>"
        "<p:spPr><a:xfrm><a:off x=\"838200\" y=\"365125\"/>"
        "<a:ext cx=\"10515600\" cy=\"1325563\"/></a:xfrm></p:spPr>"
        "<p:txBody><a:bodyPr/><a:lstStyle/>"
        + paragraph(text)
        + "</p:txBody></p:sp>"
    )


def body_shape(text):
    return (
        "<p:sp><p:nvSpPr><p:cNvPr id=\"3\" name=\"Content Placeholder 2\"/>"
        "<p:cNvSpPr><a:spLocks noGrp=\"1\"/></p:cNvSpPr>"
        "<p:nvPr><p:ph type=\"body\" idx=\"1\"/></p:nvPr></p:nvSpPr>"
        "<p:spPr><a:xfrm><a:off x=\"838200\" y=\"1825625\"/>"
        "<a:ext cx=\"10515600\" cy=\"4351338\"/></a:xfrm></p:spPr>"
        "<p:txBody><a:bodyPr/><a:lstStyle/>"
        + paragraph(text)
        + "</p:txBody></p:sp>"
    )


def picture_shape():
    return (
        "<p:pic><p:nvPicPr><p:cNvPr id=\"4\" name=\"Picture 1\"/>"
        "<p:cNvPicPr/><p:nvPr/></p:nvPicPr>"
        "<p:blipFill><a:blip r:embed=\"rId2\"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>"
        "<p:spPr><a:xfrm><a:off x=\"914400\" y=\"457200\"/>"
        "<a:ext cx=\"1828800\" cy=\"914400\"/></a:xfrm>"
        "<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr></p:pic>"
    )


def slide_xml(slide):
    shapes = title_shape(slide.get("title", "")) + body_shape(slide.get("body", ""))
    if slide.get("picture"):
        shapes += picture_shape()
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sld xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}">'
        f"<p:cSld><p:spTree>{GROUP}{shapes}</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )


def notes_xml(text):
    shapes = body_shape(text).replace('id="3"', 'id="2"', 1)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:notes xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}">'
        f"<p:cSld><p:spTree>{GROUP}{shapes}</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>"
    )


def relationships(items):
    body = "".join(
        f'<Relationship Id="{rid}" Type="{rtype}" Target="{target}"/>'
        for rid, rtype, target in items
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{REL}">{body}</Relationships>'
    )


def build_package(slides, include_media=True):
    files = {}
    presentation_rels = []
    slide_ids = []
    overrides = [
        '<Override PartName="/ppt/presentation.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
    ]
    for index, slide in enumerate(slides, 1):
        slide_ids.append(
            f'<p:sldId id="{255 + index}" r:id="rId{index}"/>'
        )
        presentation_rels.append((f"rId{index}", REL_SLIDE, f"slides/slide{index}.xml"))
        files[f"ppt/slides/slide{index}.xml"] = slide_xml(slide)
        overrides.append(
            f'<Override PartName="/ppt/slides/slide{index}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        )
        notes_items = [(f"rId{index}", REL_SLIDE, f"../slides/slide{index}.xml")]
        files[f"ppt/notesSlides/notesSlide{index}.xml"] = notes_xml(slide.get("notes", ""))
        files[f"ppt/notesSlides/_rels/notesSlide{index}.xml.rels"] = relationships(notes_items)
        overrides.append(
            f'<Override PartName="/ppt/notesSlides/notesSlide{index}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
        )
        slide_rels = [
            ("rId1", REL_NOTES, f"../notesSlides/notesSlide{index}.xml")
        ]
        if slide.get("picture"):
            slide_rels.append(("rId2", REL_IMAGE, "../media/image1.png"))
        files[f"ppt/slides/_rels/slide{index}.xml.rels"] = relationships(slide_rels)

    files["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Types xmlns="{CT}">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        + "".join(overrides)
        + "</Types>"
    )
    files["_rels/.rels"] = relationships(
        [("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument", "ppt/presentation.xml")]
    )
    files["ppt/_rels/presentation.xml.rels"] = relationships(presentation_rels)
    files["ppt/presentation.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:presentation xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}">'
        f"<p:sldIdLst>{''.join(slide_ids)}</p:sldIdLst>"
        '<p:sldSz cx="12192000" cy="6858000"/>'
        '<p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>"
    )
    if include_media:
        files["ppt/media/image1.png"] = b"\x89PNG\r\n\x1a\nsynthetic"
    return files


def write_package(path, files):
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data.encode("utf-8") if isinstance(data, str) else data)


def codes(result, category):
    return {item["code"] for item in result["issues"][category]}


slides_ok = [
    {
        "title": "Synthetic title one",
        "body": "Synthetic body one.",
        "notes": "Speaker note one explains the synthetic setup.",
        "picture": True,
    },
    {
        "title": "Synthetic title two",
        "body": "Synthetic body two.",
        "notes": "Speaker note two explains the synthetic result.",
        "picture": False,
    },
]
plan = {"slides": [{"no": 1}, {"no": 2}]}

with TemporaryDirectory() as tmp:
    deck = Path(tmp) / "synthetic.pptx"
    write_package(deck, build_package(slides_ok))
    spec = {"pptx": str(deck), "claims_plan": plan, "max_chars_per_slide": 160}
    valid = run(spec)
    assert valid["ok"], valid
    assert valid["summary"]["slide_count"] == 2
    assert valid["summary"]["slides_probed"] == 2
    assert valid["summary"]["slides_with_notes"] == 2
    assert valid["summary"]["slides_with_title_text"] == 2
    assert valid["summary"]["picture_count"] == 1
    assert valid["summary"]["media_file_count"] == 1
    assert valid["summary"]["broken_relationship_count"] == 0
    assert valid["summary"]["core_parts_ok"] is True

    empty_notes = [dict(item) for item in slides_ok]
    empty_notes[1]["notes"] = ""
    write_package(deck, build_package(empty_notes))
    result = run(spec)
    assert "empty_notes" in codes(result, "notes")

    empty_title = [dict(item) for item in slides_ok]
    empty_title[0]["title"] = ""
    write_package(deck, build_package(empty_title))
    result = run(spec)
    assert "empty_title_placeholder" in codes(result, "titles")

    prompt = [dict(item) for item in slides_ok]
    prompt[1]["body"] = "单击此处添加文本"
    write_package(deck, build_package(prompt))
    result = run(spec)
    assert "residual_placeholder_text" in codes(result, "placeholders")
    assert result["summary"]["placeholder_hit_count"] >= 1

    long_body = [dict(item) for item in slides_ok]
    long_body[0]["body"] = "x" * 180
    write_package(deck, build_package(long_body))
    result = run(spec)
    assert "slide_char_limit" in codes(result, "density")

    write_package(deck, build_package(slides_ok))
    bad_plan = run({**spec, "claims_plan": {"slides": [{}, {}, {}]}})
    assert "slide_count_mismatch" in codes(bad_plan, "plan")

    write_package(deck, build_package(slides_ok, include_media=False))
    missing_media = run(spec)
    assert "missing_relationship_target" in codes(missing_media, "media")
    assert missing_media["summary"]["broken_relationship_count"] >= 1

    files = build_package(slides_ok)
    files.pop("ppt/slides/_rels/slide1.xml.rels")
    write_package(deck, files)
    missing_rels = run(spec)
    assert "unresolved_relationship_reference" in codes(missing_rels, "media")
    assert "missing_notes" in codes(missing_rels, "notes")

    broken = Path(tmp) / "broken.pptx"
    broken.write_bytes(b"not a zip package")
    result = run({"pptx": str(broken)})
    assert "not_a_pptx_zip" in codes(result, "package")
    assert result["summary"]["slide_count"] == 0

    result = run({"pptx": str(Path(tmp) / "absent.pptx")})
    assert "file_not_found" in codes(result, "package")

print("PASS deck_probe")
