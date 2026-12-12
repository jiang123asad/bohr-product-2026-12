#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Source-linked question answering over a finite research library.

Every answer sentence carries a real ``source_id`` and a locator into a
page/section/paragraph/sentence block.  When the library has no supporting
passage the answer is ``not_in_library`` rather than a guess.

Usage:
    python run.py --input /input/case.json --task /input/task.md --out /app/output
    python run.py ... --answers /app/work/answers.json --stage finalize
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402

CHALLENGE_ID = "challenge-80dd5ddc"

QUESTION_STOP = set("""
how many much what which who when where why did does do was were is are the of in at
for to a an used use using uses according final protocol version please tell me about
""".split())


def stem(token: str) -> str:
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def terms(text: str) -> list:
    out = [stem(t) for t in K.tokenize(text)
           if t not in QUESTION_STOP and not re.fullmatch(r"v\d+", t)]
    out.extend(re.findall(r"\b\d+(?:\.\d+)?\b", text or ""))
    return out


def parse_version(value):
    if value is None:
        return None
    m = re.search(r"\d+", str(value))
    return int(m.group(0)) if m else None


def load_documents(case: dict, input_dir: Path):
    records = K.as_records(case, ("documents", "files", "library", "sources",
                                  "papers", "items", "docs"))
    docs = []
    for i, rec in enumerate(records):
        doc_id = K.first_value(rec, ("document_id", "doc_id", "source_id", "id"))
        doc_id = str(doc_id) if doc_id not in (None, "") else f"D{i + 1:03d}"
        title = K.first_value(rec, ("title", "name", "document_title", "label")) or doc_id
        path_value = K.first_value(rec, ("path", "file", "source_path", "filename"))
        text = K.first_value(rec, ("text", "content", "body", "full_text"))
        method = "inline"
        error = None
        resolved = None
        if text is None and path_value:
            candidate = Path(str(path_value))
            if not candidate.is_absolute():
                candidate = input_dir / str(path_value).replace("\\", "/")
            if candidate.exists():
                info = K.extract_text(candidate)
                text = info.get("text") or ""
                method = info.get("method")
                error = info.get("error")
                resolved = K.relative_posix(candidate, input_dir)
            else:
                error = f"document path not found: {path_value}"
                text = ""
        if text is None:
            text = ""
        docs.append({
            "document_id": doc_id,
            "title": str(title),
            "path": resolved or (str(path_value) if path_value else None),
            "version": K.first_value(rec, ("version", "version_label", "edition", "revision")),
            "text": K.normalize_newlines(text),
            "extraction_method": method,
            "error": error,
            "language": K.first_value(rec, ("language", "lang")),
            "metadata": {
                "authors": K.first_value(rec, ("authors", "author")),
                "year": K.first_value(rec, ("year", "publication_year")),
                "doi": K.first_value(rec, ("doi", "DOI")),
            },
        })
    # If the case only supplies loose files, treat each readable file as a doc.
    if not docs:
        for i, path in enumerate(K.discover_input_files(input_dir)):
            info = K.extract_text(path)
            docs.append({
                "document_id": f"D{i + 1:03d}", "title": path.stem,
                "path": K.relative_posix(path, input_dir), "version": None,
                "text": info.get("text") or "", "extraction_method": info.get("method"),
                "error": info.get("error"), "language": None, "metadata": {},
            })
    # Unique document ids.
    seen = Counter()
    for doc in docs:
        seen[doc["document_id"]] += 1
        if seen[doc["document_id"]] > 1:
            doc["document_id"] = f"{doc['document_id']}#{seen[doc['document_id']]}"
        doc["sha256"] = K.sha256_text(doc["text"]) if doc["text"] else None
        doc["words"] = K.count_words(doc["text"])
    return docs


def build_version_groups(docs):
    groups = {}
    for doc in docs:
        key = None
        if doc["version"] is not None:
            base = re.sub(r"^[Dd]?", "", doc["document_id"])
            key = re.sub(r"[#\d]+$", "", doc["document_id"])
        if key:
            groups.setdefault(key, []).append(doc)
    out = []
    for key, members in groups.items():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=lambda d: (parse_version(d["version"]) or 0,
                                                 d["document_id"]))
        latest = ordered[-1]["document_id"]
        for idx, doc in enumerate(ordered):
            doc["version_group"] = f"VG{len(out) + 1:03d}"
            doc["version_rank"] = idx + 1
            doc["is_latest"] = doc["document_id"] == latest
            doc["supersedes"] = ordered[idx - 1]["document_id"] if idx else None
        out.append({
            "version_group": f"VG{len(out) + 1:03d}",
            "document_ids": [d["document_id"] for d in ordered],
            "latest": latest,
            "ordering_basis": "numeric version, then document id",
        })
    return out


def segment_all(docs):
    blocks = []
    for doc in docs:
        if not doc["text"]:
            continue
        for block in K.segment_document(doc["text"], doc["document_id"], doc["title"]):
            block["version"] = doc.get("version")
            block["version_rank"] = doc.get("version_rank")
            block["is_latest"] = doc.get("is_latest", True)
            block["_terms"] = terms(block["text"])
            blocks.append(block)
    return blocks


def select_for_question(question: str, docs, groups):
    """Version-aware scope: explicit vN selects that version, else latest docs."""
    version_match = re.search(r"\b(?:v|version)\s*(\d+)\b", question, re.I)
    if version_match:
        wanted = int(version_match.group(1))
        selected = [d for d in docs if parse_version(d.get("version")) == wanted]
        if selected:
            return selected, f"explicit version {wanted}"
    latest = [d for d in docs if d.get("is_latest", True)]
    return latest, "latest version per document group" if groups else "all documents"


def retrieve(question, blocks, docs):
    q_terms = terms(question)
    q_set = set(q_terms)
    if not q_terms:
        return [], q_terms, {}
    df = Counter()
    for block in blocks:
        for term in set(block["_terms"]):
            df[term] += 1
    n_docs = max(1, len(docs))
    scored = []
    for block in blocks:
        b_terms = Counter(block["_terms"])
        matched = q_set & set(b_terms)
        if not matched:
            continue
        coverage = len(matched) / len(q_set)
        score = 0.0
        for term in matched:
            idf = math.log(1 + n_docs / (1 + df[term]))
            score += (1 + math.log(b_terms[term])) * idf
        score *= (0.5 + coverage)
        if K.norm_ws(question).lower() in K.norm_ws(block["text"]).lower():
            score += 2.0
        scored.append((score, coverage, block))
    scored.sort(key=lambda x: (-x[0], x[2]["doc_id"], x[2]["page"],
                               x[2]["paragraph"], x[2]["sentence"]))
    return scored, q_terms, dict(df)


def polarity(text: str):
    low = text.lower()
    neg = re.search(r"\bno significant|\bnot significant|\bno difference|\bdid not|\bnot associated|"
                    r"没有显著|无显著|未发现|不支持", low)
    pos = re.search(r"\bsignificant|\bincreased|\bhigher|\bdecreased|\blower|\bassociated|"
                    r"显著|增加|升高|降低", low)
    if neg:
        return "negative"
    if pos:
        return "positive"
    return "neutral"


def numbers(text: str):
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def detect_conflicts(evidence):
    conflicts = []
    for i in range(len(evidence)):
        for j in range(i + 1, len(evidence)):
            a, b = evidence[i], evidence[j]
            if a["source_id"] == b["source_id"]:
                continue
            ta, tb = set(terms(a["quote"])), set(terms(b["quote"]))
            if not ta or not tb:
                continue
            overlap = len(ta & tb) / len(ta | tb)
            if overlap < 0.25:
                continue
            reason = None
            if polarity(a["quote"]) != "neutral" and polarity(b["quote"]) != "neutral" \
                    and polarity(a["quote"]) != polarity(b["quote"]):
                reason = "opposite polarity"
            elif numbers(a["quote"]) and numbers(b["quote"]) and numbers(a["quote"]) != numbers(b["quote"]):
                reason = "different numbers"
            if reason:
                conflicts.append({
                    "conflict_id": f"CF{len(conflicts) + 1:03d}",
                    "question_id": a["question_id"],
                    "evidence_ids": [a["evidence_id"], b["evidence_id"]],
                    "source_ids": [a["source_id"], b["source_id"]],
                    "reason": reason,
                    "resolution": "unresolved",
                    "note": "Both passages are reported; no source is preferred without external evidence.",
                })
    return conflicts


def make_evidence(question_id, scored, limit=3):
    evidence = []
    if not scored:
        return evidence
    top_score = scored[0][0]
    used_text = set()
    for score, coverage, block in scored[:12]:
        if coverage < 0.45:
            continue
        if score < max(0.05, top_score * 0.45):
            continue
        if block["text"] in used_text:
            continue
        used_text.add(block["text"])
        evidence.append({
            "evidence_id": f"{question_id}-E{len(evidence) + 1:03d}",
            "question_id": question_id,
            "text": block["text"],
            "quote": block["text"],
            "source_id": block["doc_id"],
            "locator": block["locator"],
            "page": block["page"],
            "section": block["section"],
            "paragraph": block["paragraph"],
            "sentence": block["sentence"],
            "retrieval_score": round(score, 4),
            "coverage": round(coverage, 3),
        })
        if len(evidence) >= limit:
            break
    return evidence


def answer_question(q, blocks, docs, groups):
    qid = str(K.first_value(q, ("question_id", "id", "qid")) or "") if isinstance(q, dict) else ""
    text = str(K.first_value(q, ("question", "text", "query", "q")) or q) if isinstance(q, dict) else str(q)
    if not qid:
        qid = f"Q{answer_question.counter:03d}"
    answer_question.counter += 1
    selected, scope = select_for_question(text, docs, groups)
    selected_ids = {d["document_id"] for d in selected}
    scoped_blocks = [b for b in blocks if b["doc_id"] in selected_ids]
    scored, q_terms, df = retrieve(text, scoped_blocks, selected)
    matched_terms = sorted({t for t in q_terms if df.get(t, 0) > 0})
    missing_terms = sorted({t for t in q_terms if df.get(t, 0) == 0})
    best_coverage = scored[0][1] if scored else 0.0
    best_score = scored[0][0] if scored else 0.0
    answer = {
        "question_id": qid,
        "question": text,
        "scope": scope,
        "query_terms": q_terms,
        "matched_terms": matched_terms,
        "missing_terms": missing_terms,
        "top_score": round(best_score, 4),
        "top_coverage": round(best_coverage, 3),
        "answer_sentences": [],
        "not_in_library": False,
        "answer_kind": "extractive",
        "confidence": None,
        "evidence_conflicts": [],
        "closest_documents": [],
    }
    if not scored or best_coverage < 0.45 or (best_coverage < 0.75 and len(matched_terms) < 2):
        answer["not_in_library"] = True
        answer["answer_kind"] = "not_in_library"
        answer["answer"] = (
            f"not_in_library: the supplied library has no passage that covers this question "
            f"({', '.join(missing_terms) if missing_terms else 'insufficient term coverage'})."
        )
        answer["confidence"] = 0.0
        by_doc = {}
        for score, coverage, block in scored[:20]:
            item = by_doc.setdefault(block["doc_id"], {
                "source_id": block["doc_id"], "best_score": round(score, 3),
                "best_coverage": round(coverage, 3), "locator": block["locator"],
            })
            if score > item["best_score"]:
                item.update({"best_score": round(score, 3),
                             "best_coverage": round(coverage, 3),
                             "locator": block["locator"]})
        answer["closest_documents"] = sorted(by_doc.values(),
                                             key=lambda x: -x["best_score"])[:3]
        answer["missing_statement"] = (
            "The library does not contain evidence for: " +
            (", ".join(missing_terms) if missing_terms else "the requested combination of concepts") + ".")
        return answer

    evidence = make_evidence(qid, scored)
    conflicts = detect_conflicts(evidence)
    if conflicts:
        involved = {eid for c in conflicts for eid in c["evidence_ids"]}
        top_cov = max((e["coverage"] for e in evidence), default=0.0)
        evidence = [e for e in evidence
                    if e["evidence_id"] in involved or e["coverage"] >= top_cov]
    # Prefer the latest version; if evidence comes from superseded docs, disclose it.
    superseded = sorted({e["source_id"] for e in evidence
                         if next((d for d in docs if d["document_id"] == e["source_id"]),
                                 {}).get("is_latest") is False})
    answer["answer_sentences"] = [{
        "text": e["text"],
        "source_id": e["source_id"],
        "locator": e["locator"],
        "quote": e["quote"],
        "evidence_id": e["evidence_id"],
        "support": "direct",
        "confidence": round(min(0.95, 0.35 + 0.55 * e["coverage"]), 2),
    } for e in evidence]
    answer["evidence_conflicts"] = conflicts
    if conflicts:
        answer["answer_kind"] = "conflicting_evidence"
        answer["confidence"] = 0.35
        answer["answer"] = (
            "Conflicting evidence in the supplied library; both passages are reported and "
            "the conflict is left unresolved. " +
            " ".join(f"[{e['source_id']} {e['locator']}] {e['quote']}" for e in evidence)
        )
    else:
        answer["answer"] = " ".join(
            f"[{e['source_id']} {e['locator']}] {e['quote']}" for e in evidence)
        answer["confidence"] = round(min(0.95, 0.45 + 0.5 * best_coverage), 2)
    answer["superseded_sources"] = superseded
    if superseded:
        answer["version_note"] = (
            "Evidence includes superseded document versions: " + ", ".join(superseded) +
            ". The question's explicit version scope was honoured.")
    # Answer-level evidence rows, used by result.evidence and evidence.csv.
    answer["_evidence_rows"] = evidence
    return answer


answer_question.counter = 1


def validate_agent_answer(entry, blocks_by_locator, docs_by_id):
    """Check an agent answer sentence against the real library. Returns (ok, msg)."""
    source_id = str(entry.get("source_id") or "")
    locator = str(entry.get("locator") or "")
    quote = str(entry.get("quote") or "")
    if source_id not in docs_by_id:
        return False, f"unknown source_id {source_id}"
    if not locator.startswith(source_id + "#"):
        return False, f"locator {locator} does not belong to {source_id}"
    block = blocks_by_locator.get(locator)
    if not block:
        return False, f"locator not found: {locator}"
    if not quote or K.norm_ws(quote) not in K.norm_ws(block["text"]):
        return False, "quote is not verbatim in the cited block"
    if not str(entry.get("text") or "").strip():
        return False, "answer text is empty"
    return True, ""


def apply_agent_answers(answers, questions, blocks_by_locator, docs_by_id, result):
    if not isinstance(answers, dict):
        return
    entries = answers.get("answers")
    if not isinstance(entries, list):
        result["uncertainty"].append("answers file has no 'answers' list")
        return
    by_q = {a["question_id"]: a for a in questions}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        qid = str(entry.get("question_id") or entry.get("id") or "")
        if qid not in by_q:
            result["uncertainty"].append(f"agent answer for unknown question {qid}")
            continue
        sentences = entry.get("answer_sentences") or []
        if not isinstance(sentences, list) or not sentences:
            result["uncertainty"].append(f"{qid}: agent answer has no sentences; baseline kept")
            continue
        checked = []
        failed = None
        for sentence in sentences:
            if not isinstance(sentence, dict):
                failed = "sentence is not an object"
                break
            ok, msg = validate_agent_answer(sentence, blocks_by_locator, docs_by_id)
            if not ok:
                failed = msg
                break
            checked.append({
                "text": str(sentence.get("text")),
                "source_id": str(sentence["source_id"]),
                "locator": str(sentence["locator"]),
                "quote": str(sentence["quote"]),
                "evidence_id": f"A{len(checked) + 1:03d}",
                "support": sentence.get("support") if sentence.get("support") in
                ("direct", "partial") else "direct",
                "confidence": float(sentence.get("confidence") or 0.7),
            })
        if failed:
            result["uncertainty"].append(f"{qid}: agent answer rejected ({failed}); baseline kept")
            continue
        answer = by_q[qid]
        answer["answer_sentences"] = checked
        answer["not_in_library"] = False
        answer["answer_kind"] = "agent_extractive"
        answer["answer"] = " ".join(
            f"[{s['source_id']} {s['locator']}] {s['quote']}" for s in checked)
        answer["confidence"] = round(min(0.95, sum(s["confidence"] for s in checked) / len(checked)), 2)
        answer["evidence_conflicts"] = []
        answer["judged_by"] = "agent"
        result["uncertainty"].append(f"{qid}: answer replaced by validated agent extract")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Source-linked QA over a research library")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--stage", default="prepare", choices=("prepare", "finalize"))
    parser.add_argument("--answers", default="")
    args = parser.parse_args(argv)

    case_path = Path(args.input)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case, err = K.load_case(case_path)
    case_id = K.get_case_id(case) if case else "unknown"
    if err:
        K.error_result(out_dir, case, case_id, CHALLENGE_ID, err)
        print(err)
        return 2
    input_dir = case_path.parent

    questions = []
    for key in ("questions", "queries", "qa", "asks", "tasks"):
        value = case.get(key)
        if isinstance(value, list):
            questions = [{"question": q} if isinstance(q, str) else q
                         for q in value if isinstance(q, (str, dict))]
            break
    docs = load_documents(case, input_dir)
    result = K.result_skeleton(case_id, CHALLENGE_ID, K.get_contract(case))

    if not questions:
        result["status"] = "empty" if not docs else "partial"
        result["summary"] = "No questions were supplied; an index was built but no QA was run." if docs \
            else "No questions and no documents were supplied."
        result["counts"] = {"questions": 0, "documents": len(docs)}
        result["documents"] = [{k: v for k, v in d.items() if k != "text"} for d in docs]
        K.finalize(result, out_dir, case, input_dir, summary=result["summary"])
        return 0

    groups = build_version_groups(docs)
    blocks = segment_all(docs)
    blocks_by_locator = {b["locator"]: b for b in blocks}
    docs_by_id = {d["document_id"]: d for d in docs}

    answers = [answer_question(q, blocks, docs, groups) for q in questions]

    if args.answers and Path(args.answers).exists():
        agent_answers, aerr = K.read_json_arg(args.answers)
        if aerr:
            result["uncertainty"].append(aerr)
        else:
            apply_agent_answers(agent_answers, answers, blocks_by_locator, docs_by_id, result)

    # Conflict table across answers.
    conflicts = []
    for answer in answers:
        for conflict in answer.get("evidence_conflicts", []):
            conflicts.append(conflict)
    # Evidence CSV
    evidence_rows = []
    for answer in answers:
        for sentence in answer["answer_sentences"]:
            evidence_rows.append({
                "question_id": answer["question_id"],
                "evidence_id": sentence["evidence_id"],
                "source_id": sentence["source_id"],
                "locator": sentence["locator"],
                "quote": sentence["quote"],
                "support": sentence["support"],
                "confidence": sentence["confidence"],
            })
    K.write_csv(out_dir / "evidence.csv", evidence_rows,
                ["question_id", "evidence_id", "source_id", "locator", "quote",
                 "support", "confidence"])

    index = {
        "case_id": case_id,
        "built_by": f"{CHALLENGE_ID} v{K.VERSION}",
        "documents": [{
            "document_id": d["document_id"], "title": d["title"], "path": d["path"],
            "version": d["version"], "sha256": d["sha256"], "words": d["words"],
            "pages": max([b["page"] for b in blocks if b["doc_id"] == d["document_id"]] or [0]),
            "blocks": sum(1 for b in blocks if b["doc_id"] == d["document_id"]),
            "status": "ok" if d["text"] else "unreadable",
            "error": d["error"], "text": d["text"],
        } for d in docs],
        "version_groups": groups,
        "postings": {},
    }
    terms_index = {}
    for block in blocks:
        for term in set(term for term in block["_terms"]):
            terms_index.setdefault(term, set()).add(block["doc_id"])
    index["postings"] = {term: sorted(ids) for term, ids in
                         sorted(terms_index.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:400]}
    K.write_json(out_dir / "index.json", index)

    # Answers markdown
    lines = [f"# Source-linked answers — {case_id}", ""]
    for answer in answers:
        lines.append(f"## {answer['question_id']} · {answer['question']}")
        lines.append("")
        lines.append(f"- scope: {answer['scope']}")
        lines.append(f"- status: `{'not_in_library' if answer['not_in_library'] else answer['answer_kind']}`")
        lines.append(f"- confidence: {answer['confidence']}")
        lines.append("")
        lines.append(answer["answer"])
        lines.append("")
        if answer["answer_sentences"]:
            lines.append(K.md_table(answer["answer_sentences"],
                                    ["source_id", "locator", "quote", "support", "confidence"],
                                    ["Source", "Locator", "Quoted evidence", "Support", "Conf."]))
            lines.append("")
        if answer.get("closest_documents"):
            lines.append("Closest documents (no sufficient passage): " +
                         ", ".join(f"{c['source_id']} ({c['best_coverage']})"
                                   for c in answer["closest_documents"]))
            lines.append("")
        if answer.get("version_note"):
            lines.append(answer["version_note"])
            lines.append("")
    lines += ["## Limits", "",
              "- Answers are extractive: the sentence is the quoted source sentence.",
              "- `not_in_library` means the supplied snapshot lacks a passage; it does not "
              "mean the claim is false in the world.",
              "- No web search, no database, no full-text beyond the supplied files."]
    K.write_text(out_dir / "answers.md", "\n".join(lines))

    status = "ok"
    if any(a["not_in_library"] for a in answers) or conflicts or \
            any(d["error"] for d in docs) or any(not d["text"] for d in docs):
        status = "partial"
    result.update({
        "status": status,
        "questions": [{k: v for k, v in a.items() if not k.startswith("_")} for a in answers],
        "answers": [{k: v for k, v in a.items() if not k.startswith("_")} for a in answers],
        "documents": [{k: v for k, v in d.items() if k != "text"} for d in docs],
        "version_groups": groups,
        "evidence_conflicts": conflicts,
        "not_in_library": [a["question_id"] for a in answers if a["not_in_library"]],
        "evidence_table": "evidence.csv",
        "unresolved": conflicts,
        "counts": {
            "questions": len(answers),
            "answered": sum(1 for a in answers if not a["not_in_library"]),
            "not_in_library": sum(1 for a in answers if a["not_in_library"]),
            "conflicting": sum(1 for a in answers if a["evidence_conflicts"]),
            "documents": len(docs),
            "readable_documents": sum(1 for d in docs if d["text"]),
            "blocks": len(blocks),
            "evidence_sentences": len(evidence_rows),
        },
        "outputs": {"answers": "answers.md", "evidence": "evidence.csv",
                    "index": "index.json"},
    })
    result["evidence"] = [
        {"claim": "every answer sentence is linked", "source": "evidence.csv",
         "locator": "rows question_id/evidence_id"},
        {"claim": "index covers all supplied documents", "source": "index.json",
         "locator": "documents[].document_id"},
    ]
    if any(a["not_in_library"] for a in answers):
        ids = [a["question_id"] for a in answers if a["not_in_library"]]
        result["uncertainty"].append(f"{len(ids)} question(s) are not_in_library: {ids}")
    if conflicts:
        result["uncertainty"].append(
            f"{len(conflicts)} evidence conflict(s) remain unresolved: "
            f"{[c['conflict_id'] for c in conflicts]}")
    for doc in docs:
        if doc["error"]:
            result["missing"].append(f"{doc['document_id']}:{doc['error']}")
    result["summary"] = (
        f"Answered {sum(1 for a in answers if not a['not_in_library'])}/{len(answers)} "
        f"questions from {len(docs)} documents with sentence-level source_id + locator; "
        f"{sum(1 for a in answers if a['not_in_library'])} marked not_in_library and "
        f"{len(conflicts)} conflict(s) reported.")
    if args.stage == "finalize":
        K.add_change(result, "finalize with agent answers" if args.answers else "finalize")

    K.finalize(result, out_dir, case, input_dir,
               artifacts=[(out_dir / "answers.md", "report"),
                          (out_dir / "evidence.csv", "evidence"),
                          (out_dir / "index.json", "index")],
               summary=result["summary"],
               alias_map={"answers": "answers", "citations": "evidence",
                          "not_in_library": "not_in_library",
                          "evidence_table": "evidence_table", "unresolved": "unresolved"})
    print(json.dumps({"status": status, "questions": len(answers),
                      "not_in_library": sum(1 for a in answers if a["not_in_library"]),
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
