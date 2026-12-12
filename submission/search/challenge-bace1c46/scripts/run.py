#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Structured research-quality appraisal with evidence anchors.

Reads ``/input/case.json`` with one or more studies (full text, sections or
abstract), detects the study design, appraises design-specific risk-of-bias
domains, reporting completeness, directness, precision and applicability, and
writes a per-study appraisal table with verbatim quotes and explicit
``not_reported`` judgments.  It never invents a quality score or an impact
factor.

Standard library only.  No network calls, no credentials, no invented data.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"
CHALLENGE_ID = "challenge-bace1c46"

STUDY_CONTAINER_KEYS = ("studies", "documents", "papers", "records", "articles", "items", "corpus")
TITLE_KEYS = ("title", "article_title", "paper_title", "document_title", "display_name")
ABSTRACT_KEYS = ("abstract", "summary", "abstract_text")
TEXT_KEYS = ("full_text", "fulltext", "text", "body", "content", "manuscript")
DESIGN_KEYS = ("study_type", "design", "study_design", "design_type", "method", "article_type")
ID_KEYS = ("study_id", "id", "paper_id", "record_id", "document_id", "_map_id")
PATH_KEYS = ("path", "file", "pdf", "pdf_path", "filename")
SECTION_KEYS = ("sections", "section_texts")

JUDGMENTS = ("low", "some_concerns", "high", "not_reported", "not_applicable")
CONFIDENCE = ("high", "moderate", "low", "very_low")

DESIGN_LABELS = (
    "rct", "systematic_review", "cohort", "case_control", "cross_sectional",
    "diagnostic", "preclinical_animal", "in_vitro", "qualitative", "modeling",
    "case_report", "protocol", "other", "unknown",
)

DESIGN_CUES = (
    ("systematic_review", ("systematic review", "meta-analysis", "meta analysis", "scoping review")),
    ("rct", ("randomized controlled trial", "randomised controlled trial", "randomly assigned",
             "random allocation", "randomized trial", "randomised trial", "rct")),
    ("diagnostic", ("diagnostic accuracy", "sensitivity and specificity", "index test", "reference standard")),
    ("cohort", ("prospective cohort", "retrospective cohort", "cohort study", "follow-up study", "cohort of")),
    ("case_control", ("case-control", "case control")),
    ("cross_sectional", ("cross-sectional", "cross sectional", "population survey")),
    ("preclinical_animal", ("mice", "rats", "murine", "animal model", "in vivo")),
    ("in_vitro", ("in vitro", "cell line", "cell culture", "organoid")),
    ("qualitative", ("qualitative", "semi-structured interview", "focus group", "thematic analysis")),
    ("modeling", ("mathematical model", "simulation model", "cost-effectiveness model", "markov model")),
    ("case_report", ("case report", "case series")),
    ("protocol", ("study protocol", "registered report")),
)

STOPWORDS = set("""
a an and are as at be by for from has have in into is it its of on or that the their
this to was were with without using used study studies results effect effects among
between compared versus vs we our
""".split())

DATE_RE = re.compile(r"\b(18\d{2}|19\d{2}|20\d{2}|21\d{2})\b")
SENT_SPLIT = re.compile(r"(?<=[.!?\u3002\uff01\uff1f])\s+")


# ---------------------------------------------------------------------------
# Rubric definitions
# ---------------------------------------------------------------------------

def domain(name, question, strong, weak, negative, not_reported_items):
    return {
        "domain": name, "question": question,
        "strong": strong, "weak": weak, "negative": negative,
        "not_reported_items": not_reported_items,
    }


RUBRIC = {
    "rct": [
        domain("randomization_process",
               "Was the allocation sequence random and concealed?",
               ["computer-generated", "random number table", "allocation concealment",
                "sequentially numbered", "central randomization", "web-based randomization"],
               ["randomly assigned", "randomized", "randomised"],
               ["quasi-random", "alternation", "allocation by date", "not randomized",
                "non-randomized", "predictable allocation"],
               ["sequence generation method", "allocation concealment"]),
        domain("deviations_from_intervention",
               "Were participants analysed in the group to which they were assigned?",
               ["intention-to-treat", "intention to treat", "ITT analysis", "adherence monitored"],
               ["per-protocol", "as-treated"],
               ["no blinding", "open-label", "protocol deviations unbalanced"],
               ["intention-to-treat analysis", "protocol deviations"]),
        domain("missing_outcome_data",
               "Were outcome data complete enough to avoid bias?",
               ["complete follow-up", "no missing outcome data", "multiple imputation",
                "inverse probability weighting"],
               ["lost to follow-up", "missing outcome", "attrition"],
               ["high attrition", "withdrew", "excluded from analysis"],
               ["follow-up completeness", "handling of missing outcome data"]),
        domain("measurement_of_outcome",
               "Were outcome assessors blinded and was the outcome measured validly?",
               ["blinded outcome assessors", "outcome assessors were blinded", "outcome assessment was blinded",
                "assessors were blinded", "participants and outcome assessors were blinded",
                "double-blind", "double blind", "masked assessors", "objective outcome", "validated instrument"],
               ["blinded", "single-blind"],
               ["unblinded outcome assessment", "open-label", "self-reported outcome"],
               ["blinding of outcome assessment", "validity of the outcome measure"]),
        domain("selective_reporting",
               "Was the reported result consistent with a pre-specified analysis?",
               ["pre-registered", "preregistered", "registered protocol", "trial registration",
                "primary outcome specified"],
               ["protocol", "registered"],
               ["post hoc", "outcome switching", "not pre-registered", "selective reporting"],
               ["pre-registration", "primary outcome specification"]),
    ],
    "cohort": [
        domain("confounding",
               "Were important confounders measured and adjusted for?",
               ["adjusted for", "multivariable", "multivariate", "propensity score",
                "inverse probability weighting", "confounder"],
               ["controlled for", "regression model"],
               ["unadjusted", "crude analysis", "residual confounding", "no adjustment"],
               ["confounders", "adjustment method"]),
        domain("selection",
               "Was the study sample selected without bias?",
               ["consecutive", "population-based", "random sample", "complete sampling frame"],
               ["volunteer", "recruited"],
               ["convenience sample", "selected subgroup", "survivor bias"],
               ["sampling frame", "selection procedure"]),
        domain("classification",
               "Were exposure and outcome classified validly?",
               ["validated exposure", "structured interview", "medical records", "blinded adjudication"],
               ["self-reported", "questionnaire"],
               ["unvalidated", "proxy exposure", "recall bias"],
               ["exposure definition", "outcome definition"]),
        domain("missing_data",
               "Were missing data handled without bias?",
               ["complete data", "multiple imputation", "inverse probability weighting"],
               ["missing data", "lost to follow-up"],
               ["high missing", "complete-case analysis", "excluded"],
               ["missing data proportion", "handling method"]),
        domain("outcome_measurement",
               "Was the outcome measured objectively and consistently?",
               ["blinded", "objective", "validated instrument", "medical records"],
               ["self-reported", "questionnaire"],
               ["unblinded", "unvalidated"],
               ["outcome assessment", "measurement validity"]),
        domain("selective_reporting",
               "Was the analysis pre-specified?",
               ["pre-registered", "registered protocol"],
               ["protocol"],
               ["post hoc", "selective reporting", "outcome switching", "not pre-registered"],
               ["pre-registration", "analysis plan"]),
    ],
    "case_control": [
        domain("selection", "Were cases and controls selected appropriately?",
               ["population-based", "consecutive", "matched controls"],
               ["hospital-based", "matched"],
               ["convenience sample", "selected controls"],
               ["case definition", "control selection"]),
        domain("classification", "Was exposure assessed without differential bias?",
               ["blinded", "validated exposure", "structured interview"],
               ["self-reported", "questionnaire"],
               ["recall bias", "unblinded", "proxy"],
               ["exposure assessment", "blinding"]),
        domain("confounding", "Were confounders adjusted for?",
               ["adjusted for", "multivariable", "propensity score"],
               ["controlled for"],
               ["unadjusted", "crude analysis"],
               ["confounders", "adjustment"]),
        domain("missing_data", "Were missing data handled?",
               ["complete data", "multiple imputation"],
               ["missing data"],
               ["high missing", "complete-case analysis"],
               ["missing data"]),
        domain("selective_reporting", "Was the analysis pre-specified?",
               ["pre-registered"], ["protocol"],
               ["post hoc", "selective reporting", "not pre-registered"], ["pre-registration"]),
    ],
    "cross_sectional": [
        domain("sampling", "Was the sample representative and adequately described?",
               ["random sample", "population-based", "consecutive"],
               ["convenience sample", "volunteer"],
               ["non-representative", "selected subgroup"],
               ["sampling method", "response rate"]),
        domain("measurement", "Were exposures and outcomes measured validly?",
               ["validated instrument", "objective measure"],
               ["self-reported", "questionnaire"],
               ["unvalidated", "unblinded"],
               ["measurement instrument", "validity"]),
        domain("confounding", "Were confounders addressed?",
               ["adjusted for", "multivariable"], ["controlled for"],
               ["unadjusted"], ["confounders"]),
        domain("selective_reporting", "Was the analysis pre-specified?",
               ["pre-registered"], ["protocol"], ["post hoc"], ["pre-registration"]),
    ],
    "systematic_review": [
        domain("protocol",
               "Was a protocol registered before the review?",
               ["PROSPERO", "registered protocol", "a priori protocol", "pre-registered"],
               ["protocol"],
               ["no protocol", "not registered"],
               ["protocol registration"]),
        domain("search",
               "Was the search comprehensive and reproducible?",
               ["PubMed", "MEDLINE", "Embase", "Cochrane", "Web of Science",
                "search strategy", "systematic search", "multiple databases"],
               ["database search", "searched"],
               ["single database", "hand-searched only"],
               ["databases searched", "full search strategy"]),
        domain("study_selection",
               "Was study selection done independently and reproducibly?",
               ["two reviewers", "duplicate screening", "independent screening", "two authors"],
               ["screened", "reviewers"],
               ["single reviewer"],
               ["screening process", "reviewer independence"]),
        domain("risk_of_bias",
               "Was risk of bias assessed with a validated tool?",
               ["risk of bias", "RoB 2", "ROBINS-I", "Newcastle-Ottawa", "GRADE", "AMSTAR"],
               ["quality assessment"],
               ["no risk of bias assessment"],
               ["risk-of-bias tool", "assessment results"]),
        domain("synthesis",
               "Was the synthesis method appropriate and transparent?",
               ["random-effects", "fixed-effects", "heterogeneity", "I2", "meta-analysis",
                "effect size"],
               ["narrative synthesis", "pooled"],
               ["inappropriate pooling"],
               ["synthesis method", "heterogeneity"]),
        domain("publication_bias",
               "Was publication bias assessed?",
               ["funnel plot", "Egger", "publication bias", "trim-and-fill"],
               ["bias assessment"],
               ["not assessed"],
               ["publication-bias assessment"]),
    ],
    "diagnostic": [
        domain("patient_sampling", "Was the patient sample consecutive or random?",
               ["consecutive", "random sample", "prospective"],
               ["retrospective", "recruited"],
               ["convenience sample", "case-control design"],
               ["sampling method"]),
        domain("index_test", "Was the index test interpreted without knowledge of the reference standard?",
               ["blinded", "independent interpretation"],
               ["index test described"],
               ["unblinded", "knowledge of reference standard"],
               ["index test protocol", "blinding"]),
        domain("reference_standard", "Was the reference standard appropriate and blinded?",
               ["reference standard", "blinded", "histopathology", "follow-up"],
               ["clinical diagnosis"],
               ["no reference standard", "unblinded"],
               ["reference standard", "blinding"]),
        domain("flow_timing", "Were all patients accounted for and timing appropriate?",
               ["flow diagram", "consecutive", "all patients"],
               ["lost to follow-up"],
               ["excluded from analysis", "verification bias"],
               ["patient flow", "timing"]),
    ],
    "preclinical_animal": [
        domain("randomization", "Were animals randomly allocated?",
               ["randomly allocated", "randomized", "random allocation"],
               ["randomly assigned"],
               ["not randomized", "arbitrary allocation"],
               ["randomization method"]),
        domain("baseline", "Were baseline characteristics comparable?",
               ["baseline characteristics", "matched", "similar at baseline"],
               ["baseline"],
               ["baseline imbalance"],
               ["baseline comparison"]),
        domain("allocation_concealment", "Was allocation concealed?",
               ["allocation concealment", "sequentially numbered"],
               ["allocated"],
               ["not concealed"],
               ["allocation concealment"]),
        domain("blinding", "Were caregivers and outcome assessors blinded?",
               ["blinded", "double-blind", "masked"],
               ["single-blind"],
               ["unblinded", "open-label"],
               ["blinding"]),
        domain("housing", "Were animals housed randomly and under comparable conditions?",
               ["random housing", "same cage", "standard housing"],
               ["housed"],
               ["different housing", "cage effects"],
               ["housing conditions"]),
        domain("attrition", "Were all animals accounted for?",
               ["all animals", "no animals excluded"],
               ["excluded"],
               ["animals excluded", "high attrition"],
               ["attrition", "exclusions"]),
        domain("selective_reporting", "Were outcomes pre-specified?",
               ["pre-registered", "registered protocol"],
               ["protocol"],
               ["post hoc", "selective reporting", "not pre-registered"],
               ["pre-registration"]),
    ],
    "in_vitro": [
        domain("replication", "Were experiments replicated independently?",
               ["three independent experiments", "biological replicates", "independent repeats"],
               ["replicates", "repeated"],
               ["single experiment", "no replication"],
               ["replication"]),
        domain("controls", "Were appropriate controls included?",
               ["vehicle control", "negative control", "positive control", "sham"],
               ["control"],
               ["no control"],
               ["controls"]),
        domain("blinding", "Were outcome measurements blinded?",
               ["blinded", "masked"], ["objective measurement"],
               ["unblinded"], ["blinding"]),
        domain("selective_reporting", "Were outcomes pre-specified?",
               ["pre-registered"], ["protocol"], ["post hoc"], ["pre-registration"]),
    ],
    "qualitative": [
        domain("aim", "Was the research aim clear?", ["aim", "objective", "purpose"], ["explored"], [], ["aim"]),
        domain("design", "Was the qualitative design appropriate?", ["qualitative", "phenomenology", "grounded theory", "ethnography"], ["interviews"], [], ["design"]),
        domain("recruitment", "Was recruitment described?", ["purposive sampling", "recruited", "eligibility"], ["sampling"], [], ["recruitment"]),
        domain("data_collection", "Were data collection methods described?", ["semi-structured interview", "focus group", "field notes"], ["interview"], [], ["data collection"]),
        domain("reflexivity", "Was reflexivity addressed?", ["reflexivity", "researcher position"], ["bias"], [], ["reflexivity"]),
        domain("ethics", "Were ethical issues addressed?", ["ethics approval", "informed consent"], ["consent"], [], ["ethics"]),
        domain("analysis", "Was the analysis method transparent?", ["thematic analysis", "coding framework", "constant comparison"], ["coded"], [], ["analysis"]),
        domain("findings", "Were findings grounded in data?", ["themes", "quotes", "participant quotes"], ["findings"], [], ["findings"]),
    ],
    "modeling": [
        domain("model_structure", "Is the model structure justified?", ["model structure", "assumptions", "state-transition"], ["model"], [], ["model structure"]),
        domain("inputs", "Are input parameters sourced and transparent?", ["parameter", "transition probabilities", "sensitivity analysis"], ["inputs"], [], ["parameter sources"]),
        domain("validation", "Was the model validated?", ["validation", "calibration", "external validation"], ["validated"], [], ["validation"]),
        domain("selective_reporting", "Was the analysis pre-specified?", ["pre-registered"], ["protocol"], ["post hoc"], ["pre-registration"]),
    ],
    "case_report": [
        domain("description", "Is the case described completely?", ["history", "examination", "investigations"], ["presented"], [], ["case description"]),
        domain("follow_up", "Is follow-up reported?", ["follow-up", "outcome"], ["managed"], [], ["follow-up"]),
        domain("consent", "Was consent obtained?", ["informed consent", "consent"], [], [], ["consent"]),
    ],
    "protocol": [
        domain("protocol_completeness", "Does the protocol specify the planned methods?", ["primary outcome", "sample size", "analysis plan"], ["protocol"], [], ["outcome", "sample size", "analysis"]),
    ],
    "other": [
        domain("design_appropriateness", "Is the design appropriate to the question?", ["design", "method"], ["study"], [], ["design justification"]),
        domain("sampling", "Is sampling described?", ["sample", "participants"], ["recruited"], [], ["sampling"]),
        domain("measurement", "Are measurements described?", ["measured", "assay", "instrument"], ["assessment"], [], ["measurement"]),
        domain("analysis", "Is the analysis described?", ["analysis", "regression", "test"], ["analysed"], [], ["analysis"]),
        domain("selective_reporting", "Was the analysis pre-specified?", ["pre-registered"], ["protocol"], ["post hoc"], ["pre-registration"]),
    ],
    "unknown": [
        domain("design_appropriateness", "Can the design be determined from the text?", ["randomized", "cohort", "systematic review", "qualitative"], ["study"], [], ["design"]),
        domain("reporting", "Is enough information reported to appraise the study?", ["methods", "results"], ["reported"], [], ["methods", "results"]),
    ],
}

REPORTING_ITEMS = {
    "common": [
        ("objective", "objective/aim", ("objective", "aim of this study", "we investigated", "we examined")),
        ("design", "study design", ("randomized", "cohort", "case-control", "systematic review", "qualitative", "cross-sectional")),
        ("setting", "setting", ("hospital", "clinic", "outpatient", "community", "setting", "country", "centre", "center")),
        ("participants", "participants/sample", ("participants", "patients", "adults", "children", "mice", "rats", "samples")),
        ("eligibility", "eligibility criteria", ("inclusion criteria", "exclusion criteria", "eligible", "eligibility")),
        ("intervention", "intervention/exposure", ("intervention", "treatment", "exposure", "drug")),
        ("comparator", "comparator", ("placebo", "control group", "comparator", "usual care")),
        ("outcomes", "outcomes", ("primary outcome", "secondary outcome", "outcome", "endpoint")),
        ("sample_size", "sample size", ("sample size", "n =", "n=", "participants were", "patients were")),
        ("statistical_methods", "statistical methods", ("regression", "t-test", "t test", "anova", "mixed model", "cox", "logistic", "chi-square")),
        ("effect_estimates", "effect estimates", ("95% ci", "95% confidence interval", "hazard ratio", "odds ratio", "risk ratio", "mean difference")),
        ("adverse_events", "adverse events", ("adverse events", "side effects", "toxicity", "harms")),
        ("limitations", "limitations", ("limitation", "limitations")),
        ("funding_coi", "funding/conflicts", ("funding", "conflict of interest", "competing interests", "declaration of interest")),
        ("registration", "registration/protocol", ("registered", "registration", "prospectively registered", "protocol")),
        ("data_availability", "data availability", ("data availability", "data are available", "data can be obtained")),
    ],
    "rct": [
        ("randomization_method", "randomization method", ("randomly assigned", "randomization", "randomisation", "computer-generated")),
        ("allocation_concealment", "allocation concealment", ("allocation concealment", "sequentially numbered", "central allocation")),
        ("blinding", "blinding", ("double-blind", "double blind", "blinded", "masked")),
        ("attrition", "attrition", ("lost to follow-up", "withdrew", "discontinued", "attrition")),
    ],
    "cohort": [("confounding_adjustment", "confounding adjustment", ("adjusted for", "multivariable", "propensity score"))],
    "case_control": [("confounding_adjustment", "confounding adjustment", ("adjusted for", "multivariable", "matched"))],
    "cross_sectional": [("response_rate", "response rate", ("response rate", "participation rate"))],
    "systematic_review": [
        ("search_strategy", "search strategy", ("search strategy", "search terms", "boolean")),
        ("databases", "databases", ("pubmed", "medline", "embase", "cochrane", "web of science")),
        ("study_selection", "study selection", ("two reviewers", "duplicate screening", "independent screening")),
        ("risk_of_bias_tool", "risk-of-bias tool", ("risk of bias", "rob 2", "robins-i", "newcastle-ottawa", "amstar")),
        ("publication_bias", "publication bias", ("funnel plot", "egger", "publication bias")),
    ],
    "diagnostic": [
        ("reference_standard", "reference standard", ("reference standard", "gold standard")),
        ("blinding", "blinding", ("blinded", "independent interpretation")),
    ],
    "preclinical_animal": [
        ("randomization", "randomization", ("randomly allocated", "randomized", "random allocation")),
        ("blinding", "blinding", ("blinded", "masked")),
        ("housing", "housing", ("housing", "cage", "same room")),
    ],
    "qualitative": [
        ("reflexivity", "reflexivity", ("reflexivity", "researcher position")),
        ("ethics", "ethics", ("ethics approval", "informed consent")),
    ],
}

PICO_KEYS = ("pico", "PICO", "question_facets", "research_question_facets", "facets")
FACETS = ("population", "intervention", "comparator", "outcome", "setting")


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_text(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def load_json(path: Path):
    return json.loads(read_text(path))


def dump_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def file_sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes()) if path.exists() else ""


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def norm_space(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = " ".join(str(x) for x in value)
    return re.sub(r"\s+", " ", str(value)).strip()


def strip_html(text: str) -> str:
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def unique_keep_order(items):
    seen, out = set(), []
    for item in items:
        key = canonical_json(item) if isinstance(item, (dict, list)) else str(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def pick(raw: dict, keys):
    if not isinstance(raw, dict):
        return None, None
    for key in keys:
        if key in raw:
            value = raw[key]
            if value not in (None, "", [], {}):
                return value, key
    return None, None


def tokenize(text: str):
    tokens = []
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{2,}", norm_space(text).lower()):
        if tok in STOPWORDS:
            continue
        if len(tok) > 3 and tok.endswith("ies"):
            tok = tok[:-3] + "y"
        elif len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        tokens.append(tok)
    return unique_keep_order(tokens)


def term_present(term: str, text: str) -> bool:
    term = norm_space(term).lower()
    if not term:
        return False
    if term in text.lower():
        return True
    # token-level fallback for inflections
    tt = set(tokenize(term))
    if not tt:
        return False
    hay = set(tokenize(text))
    return tt <= hay


def looks_like_studies(value) -> bool:
    if not isinstance(value, list) or not value:
        return False
    dicts = [x for x in value if isinstance(x, dict)]
    if len(dicts) < max(1, int(0.6 * len(value))):
        return False
    return any(any(k in d for k in TITLE_KEYS + TEXT_KEYS + ABSTRACT_KEYS) for d in dicts)


def dict_of_studies(value) -> bool:
    if not isinstance(value, dict) or not value:
        return False
    vals = list(value.values())
    return all(isinstance(v, dict) for v in vals) and any(
        any(k in v for k in TITLE_KEYS + TEXT_KEYS + ABSTRACT_KEYS) for v in vals
    )


# ---------------------------------------------------------------------------
# Study adapter and text
# ---------------------------------------------------------------------------

def extract_studies(case):
    if isinstance(case, list):
        return [dict(x) for x in case if isinstance(x, dict)]
    if not isinstance(case, dict):
        return []
    for key in STUDY_CONTAINER_KEYS:
        value = case.get(key)
        if value in (None, "", [], {}):
            continue
        if isinstance(value, list) and looks_like_studies(value):
            return [dict(x) for x in value if isinstance(x, dict)]
        if isinstance(value, dict):
            for list_key in ("studies", "documents", "papers", "records", "items", "articles"):
                item = value.get(list_key)
                if isinstance(item, list) and looks_like_studies(item):
                    return [dict(x) for x in item if isinstance(x, dict)]
            if dict_of_studies(value):
                out = []
                for map_id, rec in value.items():
                    rec = dict(rec)
                    rec.setdefault("_map_id", str(map_id))
                    out.append(rec)
                return out
    if dict_of_studies(case):
        out = []
        for map_id, rec in case.items():
            rec = dict(rec)
            rec.setdefault("_map_id", str(map_id))
            out.append(rec)
        return out
    return []


def extract_pdf_text(path: Path):
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        return "", "pdf text not extracted: the optional 'pypdf' package is not installed"
    try:
        reader = PdfReader(str(path))
        parts = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
        return "\n\n".join(parts), ""
    except Exception as exc:  # noqa: BLE001
        return "", f"pdf text not extracted: {exc}"


def build_text(raw, case_dir: Path):
    """Return (text, sections, full_text_available, source, warnings, abstract)."""
    abstract = strip_html(norm_space(pick(raw, ABSTRACT_KEYS)[0]))
    sections = []
    warnings = []
    text = ""
    source = ""

    sections_value, _ = pick(raw, SECTION_KEYS)
    if isinstance(sections_value, dict) and sections_value:
        cursor = 0
        chunks = []
        for heading, body in sections_value.items():
            body = strip_html(norm_space(body))
            if not body:
                continue
            block = f"{heading}\n{body}\n\n"
            start = cursor + len(heading) + 1
            sections.append({"heading": norm_space(heading), "start": start, "end": start + len(body)})
            chunks.append(block)
            cursor += len(block)
        text = "".join(chunks)
        source = "sections"
    elif isinstance(sections_value, list) and sections_value:
        cursor = 0
        chunks = []
        for i, item in enumerate(sections_value):
            if isinstance(item, dict):
                heading = norm_space(item.get("heading") or item.get("title") or f"Section {i + 1}")
                body = strip_html(norm_space(item.get("text") or item.get("content") or ""))
            else:
                heading, body = f"Section {i + 1}", strip_html(norm_space(item))
            if not body:
                continue
            block = f"{heading}\n{body}\n\n"
            start = cursor + len(heading) + 1
            sections.append({"heading": heading, "start": start, "end": start + len(body)})
            chunks.append(block)
            cursor += len(block)
        text = "".join(chunks)
        source = "sections"

    if not text:
        body, _ = pick(raw, TEXT_KEYS)
        if body:
            text = strip_html(norm_space(body)) if isinstance(body, str) else ""
            source = "full_text"

    if not text:
        path_value, _ = pick(raw, PATH_KEYS)
        if path_value:
            path = Path(str(path_value))
            if not path.is_absolute():
                path = case_dir / path
            if path.exists() and path.suffix.lower() == ".pdf":
                text, warning = extract_pdf_text(path)
                if warning:
                    warnings.append(warning)
                source = "pdf"
            elif path.exists() and path.suffix.lower() in (".txt", ".md"):
                text = read_text(path)
                source = "text_file"
            else:
                warnings.append(f"study file not readable: {path_value}")
        if not text and abstract:
            text = abstract
            source = "abstract"
            warnings.append("only the abstract is available; full-text appraisal is not possible")

    if not text and abstract:
        text = abstract
        source = "abstract"
    full_text = source in ("sections", "full_text", "pdf", "text_file") and len(text) > max(len(abstract) + 80, 400)
    if source == "abstract":
        full_text = False
    return text, sections, full_text, source, warnings, abstract


def section_at(sections, offset):
    if sections and offset < sections[0]["start"]:
        return sections[0]["heading"]
    for sec in sections:
        if sec["start"] <= offset < sec["end"]:
            return sec["heading"]
    return "text"


def find_evidence(text, sections, cue):
    if not text or not cue:
        return None
    pattern = cue
    if not pattern.startswith("re:"):
        escaped = re.escape(pattern)
        if re.match(r"^[A-Za-z0-9]", pattern) and re.search(r"[A-Za-z0-9]$", pattern):
            escaped = r"\b" + escaped + r"\b"
        pattern = escaped
    else:
        pattern = pattern[3:]
    match = re.search(pattern, text, flags=re.I)
    if not match:
        return None
    start, end = match.start(), match.end()
    left = max(0, start - 140)
    right = min(len(text), end + 200)
    window = text[left:right]
    # expand to sentence boundaries inside the window
    starts = [m.end() for m in re.finditer(r"[.!?\u3002\uff01\uff1f]\s+|\n+", window)]
    begin = 0
    for pos in starts:
        if pos <= start - left:
            begin = pos
    ends = [m.start() for m in re.finditer(r"[.!?\u3002\uff01\uff1f]\s+", window)]
    finish = len(window)
    for pos in ends:
        if pos >= end - left:
            finish = pos + 1
            break
    quote = window[begin:finish].strip()
    quote = re.sub(r"^#+\s*", "", quote)
    if len(quote) > 320:
        quote = quote[:317].rstrip() + "..."
    quote_offset = text.find(quote, max(0, left + begin - 5))
    if quote_offset < 0:
        quote_offset = start
    return {"quote": quote, "offset": quote_offset, "cue_offset": start,
            "section": section_at(sections, quote_offset)}


def evidence_verbatim(text, quote, offset=None):
    if not quote:
        return False
    if quote.endswith("..."):
        return quote[:-3].strip() in text
    if offset is not None and 0 <= offset <= len(text) - len(quote) and text[offset:offset + len(quote)] == quote:
        return True
    return quote in text


# ---------------------------------------------------------------------------
# Design detection
# ---------------------------------------------------------------------------

def detect_design(raw, text, title):
    explicit, key = pick(raw, DESIGN_KEYS)
    explicit_text = norm_space(explicit).lower()
    haystack = f"{title} {text[:4000]}".lower()
    if explicit_text:
        for label, cues in DESIGN_CUES:
            if label in explicit_text or any(cue in explicit_text for cue in cues):
                return {"label": label, "raw": explicit_text, "source": f"field:{key}",
                        "confidence": 0.9, "evidence": find_evidence(text, [], explicit_text) or {"quote": norm_space(explicit), "section": "metadata", "offset": None}}
    for label, cues in DESIGN_CUES:
        for cue in cues:
            if cue in haystack:
                return {"label": label, "raw": explicit_text, "source": "text_cue",
                        "confidence": 0.7, "evidence": find_evidence(text, [], cue)}
    return {"label": "unknown", "raw": explicit_text, "source": "none", "confidence": 0.0,
            "evidence": None}


def rubric_for(design):
    return RUBRIC.get(design) or RUBRIC["other"]


# ---------------------------------------------------------------------------
# Domain judgement
# ---------------------------------------------------------------------------

def numeric_attrition(text):
    best = None
    for match in re.finditer(r"(\d{1,3}(?:\.\d+)?)\s*%\s*(?:of\s+(?:participants|patients|animals|samples)\s*)?(?:were\s+)?(?:lost|withdrawn|missing|excluded|dropped)", text, re.I):
        value = float(match.group(1))
        if best is None or value > best[0]:
            best = (value, match.start())
    return best


def judge_domain(text, sections, rule):
    strong_ev = None
    strong_cue = ""
    for cue in rule["strong"]:
        ev = find_evidence(text, sections, cue)
        if ev:
            strong_ev, strong_cue = ev, cue
            break
    weak_ev = None
    weak_cue = ""
    for cue in rule["weak"]:
        ev = find_evidence(text, sections, cue)
        if ev:
            weak_ev, weak_cue = ev, cue
            break
    neg_ev = None
    neg_cue = ""
    for cue in rule["negative"]:
        ev = find_evidence(text, sections, cue)
        if ev:
            neg_ev, neg_cue = ev, cue
            break

    # "pre-registered" inside "not pre-registered" is not positive evidence.
    if strong_ev:
        cue_pos = strong_ev.get("cue_offset", strong_ev.get("offset", 0))
        prefix = text[max(0, cue_pos - 14):cue_pos].lower()
        if re.search(r"\b(not|no|never|without)\s+$", prefix):
            if not neg_ev:
                neg_ev = strong_ev
                neg_cue = "negated: " + strong_cue
            strong_ev, strong_cue = None, ""

    judgment, rationale, evidence, rule_id = "not_reported", "", [], "NR0"
    if neg_ev:
        if strong_ev:
            judgment, rule_id = "some_concerns", "CONFLICT"
            rationale = f"supporting evidence ('{strong_cue}') conflicts with explicit negative evidence ('{neg_cue}')"
            evidence = [strong_ev, neg_ev]
        else:
            judgment, rule_id = "high", "HIGH_NEG"
            rationale = f"explicit negative evidence: '{neg_cue}'"
            evidence = [neg_ev]
    elif strong_ev:
        judgment, rule_id = "low", "LOW_STRONG"
        rationale = f"explicit methodological detail: '{strong_cue}'"
        evidence = [strong_ev]
    elif weak_ev:
        judgment, rule_id = "some_concerns", "SOME_WEAK"
        rationale = f"the domain is mentioned ('{weak_cue}') but the detail needed for a low-risk judgment is absent"
        evidence = [weak_ev]
    else:
        judgment, rule_id = "not_reported", "NR0"
        rationale = "the text does not report this domain; absence is not treated as high risk"
        evidence = []

    if rule["domain"] in ("missing_outcome_data", "missing_data", "attrition"):
        att = numeric_attrition(text)
        if att:
            value, pos = att
            att_pattern = (rf"(?<!\d){value:g}\s*%\s*(?:of\s+(?:participants|patients|animals|samples)\s*)?"
                           r"(?:were\s+)?(?:lost|withdrawn|missing|excluded|dropped)")
            quote = find_evidence(text, sections, "re:" + att_pattern)
            if quote:
                if value >= 20:
                    judgment, rule_id = "high", "ATTRITION_HIGH"
                    rationale = f"reported attrition/missingness of {value:g}% (>=20%)"
                    evidence = [quote]
                elif value >= 10:
                    judgment, rule_id = "some_concerns", "ATTRITION_MID"
                    rationale = f"reported attrition/missingness of {value:g}% (10-19%)"
                    evidence = [quote]
                else:
                    judgment, rule_id = "low", "ATTRITION_LOW"
                    rationale = f"reported attrition/missingness of {value:g}% (<10%)"
                    evidence = [quote]

    return {
        "domain": rule["domain"],
        "question": rule["question"],
        "judgment": judgment,
        "rationale": rationale,
        "rule_id": rule_id,
        "evidence": evidence,
        "not_reported_items": list(rule["not_reported_items"]) if judgment == "not_reported" else [],
        "cue": strong_cue or weak_cue or neg_cue,
    }


# ---------------------------------------------------------------------------
# Reporting, directness, precision, applicability
# ---------------------------------------------------------------------------

def reporting_items_for(design):
    return REPORTING_ITEMS["common"] + REPORTING_ITEMS.get(design, [])


def appraise_reporting(text, sections, design):
    items = []
    reported = 0
    applicable = 0
    for item_id, label, cues in reporting_items_for(design):
        ev = None
        cue_used = ""
        for cue in cues:
            ev = find_evidence(text, sections, cue)
            if ev:
                cue_used = cue
                break
        status = "reported" if ev else "not_reported"
        applicable += 1
        if ev:
            reported += 1
        items.append({
            "item": item_id,
            "label": label,
            "status": status,
            "evidence": ev,
            "cue": cue_used,
        })
    return {
        "items": items,
        "reported_items": reported,
        "applicable_items": applicable,
        "reporting_completeness": round(reported / applicable, 4) if applicable else None,
        "not_reported_items": [i["item"] for i in items if i["status"] == "not_reported"],
    }


def normalize_pico(case):
    if not isinstance(case, dict):
        return {}
    raw = None
    for key in PICO_KEYS:
        if isinstance(case.get(key), dict):
            raw = case[key]
            break
    if raw is None:
        return {}
    out = {}
    for facet in FACETS:
        value = raw.get(facet) or raw.get(facet.upper()) or raw.get(facet.capitalize())
        if value is None:
            continue
        if isinstance(value, str):
            parts = [p for p in re.split(r"[;,]", value) if norm_space(p)]
            out[facet] = [norm_space(p) for p in parts] or [norm_space(value)]
        elif isinstance(value, list):
            out[facet] = [norm_space(v) for v in value if norm_space(v)]
        elif isinstance(value, dict):
            terms = value.get("terms") or value.get("keywords") or value.get("values")
            if isinstance(terms, list):
                out[facet] = [norm_space(v) for v in terms if norm_space(v)]
    return out


def facet_status(text, terms):
    if not terms:
        return {"status": "unknown", "matched": [], "missing": [], "ratio": None}
    matched = [t for t in terms if term_present(t, text)]
    ratio = len(matched) / len(terms)
    if ratio >= 0.8:
        status = "match"
    elif ratio >= 0.4:
        status = "partial"
    elif ratio > 0:
        status = "mismatch"
    else:
        status = "mismatch"
    return {"status": status, "matched": matched,
            "missing": [t for t in terms if t not in matched], "ratio": round(ratio, 4)}


def appraise_directness(text, pico, question):
    facets = {}
    if pico:
        for facet in FACETS:
            fs = facet_status(text, pico.get(facet, []))
            if facet == "setting" and fs["status"] == "mismatch" and not fs["matched"]:
                fs["status"] = "unknown"
            facets[facet] = fs
        core = [facets[f]["status"] for f in ("population", "intervention", "outcome")]
        score_values = [{"match": 1.0, "partial": 0.5, "mismatch": 0.0, "unknown": None}[s] for s in core]
        score_values = [v for v in score_values if v is not None]
        score = sum(score_values) / len(score_values) if score_values else 0.0
        if all(s == "match" for s in core):
            overall = "direct"
        elif score >= 0.5:
            overall = "partial"
        elif score > 0:
            overall = "indirect"
        else:
            overall = "unknown"
        if facets["setting"]["status"] == "mismatch" and overall == "direct":
            overall = "partial"
        if facets["comparator"]["status"] == "mismatch" and overall == "direct":
            overall = "partial"
        return {"pico_available": True, "facets": facets, "overall": overall,
                "score": round(score, 4), "question_coverage": None,
                "rationale": f"core facet statuses: population={core[0]}, intervention={core[1]}, outcome={core[2]}; score={score:.2f}"}
    q_tokens = tokenize(question or "")
    if not q_tokens:
        return {"pico_available": False, "facets": {}, "overall": "unknown",
                "score": None, "question_coverage": None,
                "rationale": "no PICO and no research question supplied; directness cannot be judged"}
    matched = [t for t in q_tokens if term_present(t, text)]
    ratio = len(matched) / len(q_tokens)
    if ratio >= 0.6:
        overall = "direct"
    elif ratio >= 0.3:
        overall = "partial"
    else:
        overall = "indirect"
    return {"pico_available": False, "facets": {}, "overall": overall,
            "score": round(ratio, 4), "question_coverage": round(ratio, 4),
            "rationale": f"no explicit PICO; {len(matched)}/{len(q_tokens)} question terms occur in the text"}


def first_number(text, patterns):
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            try:
                return int(float(match.group(1).replace(",", ""))), match
            except (ValueError, IndexError):
                continue
    return None, None


def appraise_precision(text, sections):
    sample, sample_match = first_number(text, [
        r"\bn\s*=\s*(\d{1,3}(?:,\d{3})+|\d{1,7})\b",
        r"\b(\d{1,3}(?:,\d{3})+|\d{1,7})\s+(?:participants|patients|adults|children|subjects|mice|rats|samples|records)\b",
        r"sample size of\s+(\d{1,3}(?:,\d{3})+|\d{1,7})\b",
    ])
    ci_match = re.search(r"95\s*%\s*(?:confidence interval|ci)|\bCI\s*[:=]?\s*[\d.\-]", text, re.I)
    effect_match = re.search(r"\b(?:hazard ratio|odds ratio|risk ratio|relative risk|mean difference|difference|reduction|change)\b[^.\n]{0,40}?[-]?\d+(?:\.\d+)?", text, re.I)
    if effect_match and re.search(r"\bp\s*[<>=]", effect_match.group(0), re.I):
        effect_match = None
    p_match = re.search(r"\bp\s*[<>=]\s*0?\.\d+", text, re.I)

    evidence = []
    for label, match in (("sample_size", sample_match), ("confidence_interval", ci_match),
                         ("effect_estimate", effect_match), ("p_value", p_match)):
        if match:
            ev = find_evidence(text, sections, "re:" + re.escape(match.group(0)))
            evidence.append({"field": label, "value": match.group(0), "evidence": ev})

    if sample is not None and sample >= 100 and ci_match and effect_match:
        judgment = "adequate"
        rationale = f"sample size {sample}, effect estimate and 95% CI are reported"
    elif sample is not None and (ci_match or effect_match):
        judgment = "limited"
        rationale = f"sample size {sample} with an effect estimate or CI; precision cannot be fully judged without the full model"
    elif sample is not None:
        judgment = "limited" if sample >= 100 else "very_limited"
        rationale = f"sample size {sample}, but no confidence interval or effect estimate is reported"
    elif ci_match or effect_match:
        judgment = "limited"
        rationale = "an effect estimate or CI is reported, but the sample size is not"
    elif p_match:
        judgment = "very_limited"
        rationale = "only a p-value is reported; no sample size or confidence interval"
    else:
        judgment = "not_reported"
        rationale = "no sample size, effect estimate, confidence interval or p-value is reported"

    return {
        "sample_size": sample,
        "confidence_interval_reported": bool(ci_match),
        "effect_estimate_reported": bool(effect_match),
        "p_value_reported": bool(p_match),
        "precision_judgment": judgment,
        "rationale": rationale,
        "evidence": evidence,
    }


def appraise_applicability(directness, pico):
    overall = directness.get("overall")
    setting = (directness.get("facets") or {}).get("setting", {}).get("status")
    if overall == "direct" and setting in ("match", "unknown", None):
        label = "high"
        rationale = "population, intervention and outcome match the question; setting is compatible or unspecified"
    elif overall == "partial":
        label = "moderate"
        rationale = "at least one PICO facet is partial or the setting differs"
    elif overall == "indirect":
        label = "low"
        rationale = "core PICO facets do not match the question"
    else:
        label = "unknown"
        rationale = "directness could not be established"
    return {"judgment": label, "rationale": rationale, "setting_status": setting}


def derive_overall(study):
    domains = study["domains"]
    high = [d["domain"] for d in domains if d["judgment"] == "high"]
    some = [d["domain"] for d in domains if d["judgment"] == "some_concerns"]
    nr = [d["domain"] for d in domains if d["judgment"] == "not_reported"]
    na = [d["domain"] for d in domains if d["judgment"] == "not_applicable"]
    if high:
        rob = "high"
    elif some or len(nr) >= 2:
        rob = "some_concerns"
    elif not nr and not some:
        rob = "low"
    elif nr:
        rob = "some_concerns"
    else:
        rob = "unassessed"

    directness = study["directness"]["overall"]
    precision = study["precision"]["precision_judgment"]
    reporting = study["reporting"]["reporting_completeness"]
    full_text = study["full_text_available"]
    design = study["design"]["label"]
    reasons = []
    confidence = "high"
    if design == "unknown":
        confidence, reasons = "low", ["study design could not be determined"]
    elif len(high) >= 2:
        confidence, reasons = "very_low", [f"{len(high)} domains at high risk of bias"]
    elif high:
        confidence, reasons = "low", [f"high risk of bias in: {', '.join(high)}"]
    elif not full_text:
        confidence, reasons = "low", ["only the abstract is available; most domains cannot be assessed"]
    elif directness in ("indirect", "unknown"):
        confidence, reasons = "low", [f"directness is {directness}"]
    elif precision in ("not_reported", "very_limited"):
        confidence, reasons = "low", [f"precision is {precision}"]
    elif len(nr) >= 3:
        confidence, reasons = "low", [f"{len(nr)} domains are not reported"]
    elif some or directness == "partial" or precision == "limited" or (reporting is not None and reporting < 0.75):
        confidence, reasons = "moderate", []
        if some:
            reasons.append(f"some concerns in: {', '.join(some)}")
        if directness == "partial":
            reasons.append("directness is partial")
        if precision == "limited":
            reasons.append("precision is limited")
        if reporting is not None and reporting < 0.75:
            reasons.append(f"reporting completeness is {reporting:.2f}")
    else:
        confidence, reasons = "high", ["no high-risk domain, direct question match, adequate/limited precision, reporting >=0.75"]
    if len(nr) >= 3 and confidence == "moderate":
        confidence = "low"
        reasons.append(f"{len(nr)} domains are not reported")

    return {
        "overall_risk_of_bias": rob,
        "overall_confidence": confidence,
        "confidence_rationale": reasons,
        "domain_counts": {
            "low": sum(1 for d in domains if d["judgment"] == "low"),
            "some_concerns": len(some),
            "high": len(high),
            "not_reported": len(nr),
            "not_applicable": len(na),
        },
        "high_risk_domains": high,
        "not_reported_domains": nr,
    }


# ---------------------------------------------------------------------------
# Study appraisal
# ---------------------------------------------------------------------------

def appraise_study(raw, case, case_dir, index):
    study_id = norm_space(pick(raw, ID_KEYS)[0]) or f"S{index + 1:03d}"
    title = norm_space(pick(raw, TITLE_KEYS)[0])
    text, sections, full_text, source, warnings, abstract = build_text(raw, case_dir)
    design = detect_design(raw, text, title)
    rubric = rubric_for(design["label"])

    domains = [judge_domain(text, sections, rule) for rule in rubric]
    reporting = appraise_reporting(text, sections, design["label"])
    pico = normalize_pico(case)
    question = norm_space(pick(case, ("research_question", "question", "objective", "topic"))[0]) if isinstance(case, dict) else ""
    directness = appraise_directness(text, pico, question)
    precision = appraise_precision(text, sections)
    applicability = appraise_applicability(directness, pico)

    study = {
        "study_id": study_id,
        "title": title,
        "abstract": abstract,
        "design": design,
        "text_source": source,
        "full_text_available": full_text,
        "text_chars": len(text),
        "domains": domains,
        "reporting": reporting,
        "directness": directness,
        "precision": precision,
        "applicability": applicability,
        "appraisal_mode": "heuristic",
        "warnings": warnings,
    }
    study.update(derive_overall(study))
    study["needs_review"] = bool(
        study["high_risk_domains"] or study["not_reported_domains"] or design["label"] == "unknown" or not full_text
    )
    study["not_reported"] = unique_keep_order(
        [f"domain:{d}" for d in study["not_reported_domains"]] +
        [f"reporting:{i}" for i in reporting["not_reported_items"]]
    )
    study["high_risk"] = [f"domain:{d}" for d in study["high_risk_domains"]]
    return study


def apply_judgments(studies, judgments, warnings):
    index = {s["study_id"]: s for s in studies}
    applied = 0
    for study_id, payload in (judgments or {}).items():
        study = index.get(str(study_id))
        if not study or not isinstance(payload, dict):
            warnings.append(f"judgment for unknown study ignored: {study_id}")
            continue
        if payload.get("design") in DESIGN_LABELS:
            study["design"]["label"] = payload["design"]
            study["design"]["source"] = "agent"
            study["design"]["confidence"] = 0.95
        for name, judgment in (payload.get("domains") or {}).items():
            target = next((d for d in study["domains"] if d["domain"] == name), None)
            if not target:
                warnings.append(f"{study_id}: unknown domain {name}")
                continue
            if isinstance(judgment, str):
                judgment = {"judgment": judgment}
            if not isinstance(judgment, dict) or judgment.get("judgment") not in JUDGMENTS:
                warnings.append(f"{study_id}/{name}: invalid judgment ignored")
                continue
            quote = norm_space(judgment.get("quote") or "")
            if not quote and isinstance(judgment.get("evidence"), list) and judgment["evidence"]:
                first = judgment["evidence"][0]
                if isinstance(first, dict):
                    quote = norm_space(first.get("quote") or "")
            if judgment["judgment"] != "not_reported":
                if not quote:
                    warnings.append(f"{study_id}/{name}: agent judgment without a verbatim quote ignored")
                    continue
                if not evidence_verbatim(study.get("_text", ""), quote, judgment.get("offset")):
                    warnings.append(f"{study_id}/{name}: quote not found verbatim; judgment ignored")
                    continue
            target["judgment"] = judgment["judgment"]
            target["rationale"] = norm_space(judgment.get("rationale")) or "agent judgment"
            target["rule_id"] = "AGENT"
            target["evidence"] = ([{"quote": quote, "section": judgment.get("section", "text"), "offset": judgment.get("offset")}]
                                  if quote else [])
            target["not_reported_items"] = [] if judgment["judgment"] != "not_reported" else target["not_reported_items"]
            study["appraisal_mode"] = "mixed"
            applied += 1
        if payload.get("overall_confidence") in CONFIDENCE:
            study["overall_confidence_override"] = payload["overall_confidence"]
        if payload.get("notes"):
            study["agent_notes"] = norm_space(payload["notes"])
    for study in studies:
        study.update(derive_overall(study))
        if study.get("overall_confidence_override") in CONFIDENCE:
            study["overall_confidence"] = study["overall_confidence_override"]
        study["needs_review"] = bool(
            study["high_risk_domains"] or study["not_reported_domains"] or study["design"]["label"] == "unknown" or not study["full_text_available"]
        )
        study["not_reported"] = unique_keep_order(
            [f"domain:{d}" for d in study["not_reported_domains"]] +
            [f"reporting:{i}" for i in study["reporting"]["not_reported_items"]]
        )
        study["high_risk"] = [f"domain:{d}" for d in study["high_risk_domains"]]
    return applied


# ---------------------------------------------------------------------------
# Contract adapter
# ---------------------------------------------------------------------------

ALIAS_PATTERNS = [
    (r"case(_id)?$", "case_id"),
    (r"status|state$", "status"),
    (r"stud(y|ies)|paper|article|document", "studies"),
    (r"domain|risk|bias", "domain_summary"),
    (r"report", "reporting_summary"),
    (r"direct|pico|relevan", "directness_summary"),
    (r"precision|sample|power", "precision_summary"),
    (r"applicab|generaliz", "applicability_summary"),
    (r"confidence|certainty|grade", "confidence_summary"),
    (r"not_reported|missing", "not_reported"),
    (r"high_risk|serious", "high_risk"),
    (r"evidence|quote|anchor", "evidence"),
    (r"uncertain|caveat|limitation", "uncertainty"),
    (r"count|stat", "counts"),
    (r"rubric|checklist", "rubric"),
    (r"note|summary", "summary"),
]


def apply_contract(contract, result):
    if contract is None:
        return None, {"present": False, "filled": {}, "unmapped": []}
    if not isinstance(contract, dict):
        return contract, {"present": True, "filled": {}, "unmapped": [], "note": "non-object contract echoed"}
    filled, unmapped = {}, []
    keys = [k for k in contract.keys() if k not in ("required_fields", "fields", "properties", "required")]
    for container in ("required_fields", "fields", "properties", "required"):
        value = contract.get(container)
        if isinstance(value, list):
            keys.extend([x for x in value if isinstance(x, str)])
        elif isinstance(value, dict):
            keys.extend([x for x in value.keys() if isinstance(x, str)])
    for key in unique_keep_order(keys):
        if key in result:
            filled[key] = key
            continue
        low = key.lower()
        target = None
        for pattern, candidate in ALIAS_PATTERNS:
            if re.search(pattern, low):
                target = candidate
                break
        if target and target in result:
            result[key] = result[target]
            filled[key] = target
        else:
            result[key] = None
            unmapped.append(key)
    return contract, {"present": True, "filled": filled, "unmapped": unmapped}


# ---------------------------------------------------------------------------
# Self-check
# ---------------------------------------------------------------------------

def self_check(result, studies):
    errors, warnings = [], []
    for study in studies:
        sid = study["study_id"]
        if study["design"]["label"] not in DESIGN_LABELS:
            errors.append(f"{sid}: invalid design")
        for domain in study["domains"]:
            if domain["judgment"] not in JUDGMENTS:
                errors.append(f"{sid}/{domain['domain']}: invalid judgment")
            if domain["judgment"] == "high" and not domain["evidence"]:
                errors.append(f"{sid}/{domain['domain']}: high risk without evidence")
            if domain["judgment"] == "low" and not domain["evidence"]:
                errors.append(f"{sid}/{domain['domain']}: low risk without evidence")
            for ev in domain["evidence"]:
                if not evidence_verbatim(study.get("_text", ""), ev.get("quote", ""), ev.get("offset")):
                    errors.append(f"{sid}/{domain['domain']}: quote not verbatim")
        if study["overall_confidence"] not in CONFIDENCE:
            errors.append(f"{sid}: invalid overall confidence")
        if result["scoring"]["numeric_quality_score"] is not None:
            errors.append("numeric quality score must stay null")
        if result["scoring"]["impact_factor"] is not None:
            errors.append("impact factor must stay null")
    if result["counts"].get("studies") != len(studies):
        errors.append("counts.studies mismatch")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "checked_at": now_iso()}


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def run(case_path: Path, task_path: Path, out_dir: Path, judgments_path: Path | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    task_text = read_text(task_path) if task_path.exists() else ""
    case, case_error = {}, ""
    if case_path.exists():
        try:
            case = load_json(case_path)
        except Exception as exc:  # noqa: BLE001
            case_error = f"case.json could not be parsed: {exc}"
    else:
        case_error = f"case.json not found: {case_path}"

    case_id = "unknown-case"
    if isinstance(case, dict):
        case_id = norm_space(pick(case, ("case_id", "caseId", "id", "name"))[0]) or "unknown-case"

    raw_studies = extract_studies(case if isinstance(case, dict) else case)
    studies = [appraise_study(raw, case if isinstance(case, dict) else {}, case_path.parent, i)
               for i, raw in enumerate(raw_studies)]

    # Keep the text only for evidence verification, not for the JSON output.
    for study, raw in zip(studies, raw_studies):
        text, _sections, _full, _source, _warn, _abstract = build_text(raw, case_path.parent)
        study["_text"] = text

    warnings = []
    judgments = {}
    judgments_error = ""
    if judgments_path:
        if judgments_path.exists():
            try:
                judgments = load_json(judgments_path)
                if isinstance(judgments, dict) and isinstance(judgments.get("studies"), dict):
                    judgments = judgments["studies"]
            except Exception as exc:  # noqa: BLE001
                judgments_error = f"judgments file could not be parsed: {exc}"
                warnings.append(judgments_error)
        else:
            warnings.append(f"judgments file not found: {judgments_path}")
    applied = apply_judgments(studies, judgments, warnings) if judgments else 0

    missing = []
    if not raw_studies:
        missing.append("studies: no study records supplied")
    for study in studies:
        if not study["full_text_available"]:
            missing.append(f"{study['study_id']}: full text unavailable (source={study['text_source']})")
        if study["design"]["label"] == "unknown":
            missing.append(f"{study['study_id']}: study design not determinable")
        if study["precision"]["sample_size"] is None:
            missing.append(f"{study['study_id']}: sample size not reported")
        if study["warnings"]:
            missing.extend([f"{study['study_id']}: {w}" for w in study["warnings"]])

    pico = normalize_pico(case if isinstance(case, dict) else {})
    question = norm_space(pick(case, ("research_question", "question", "objective", "topic"))[0]) if isinstance(case, dict) else ""
    if not pico:
        missing.append("pico: no explicit PICO provided; facet-level directness is unavailable")

    uncertainty = []
    if case_error:
        uncertainty.append(case_error)
    uncertainty.extend(warnings)
    uncertainty.append("This is a structured appraisal of the supplied text, not peer review, a GRADE panel, or a clinical recommendation.")
    uncertainty.append("'not_reported' means the text does not report the item; it is not treated as high risk and not backfilled.")
    uncertainty.append("Overall confidence describes confidence in this appraisal given the available text, not certainty of the study's effect.")
    if any(not s["full_text_available"] for s in studies):
        uncertainty.append("At least one study has only an abstract; most risk-of-bias domains cannot be assessed and confidence is capped at low.")
    if not pico:
        uncertainty.append("No explicit PICO was supplied; directness is based on question-term coverage and is coarser.")
    if applied:
        uncertainty.append(f"{applied} agent judgment(s) were applied; each non-not_reported judgment required a verbatim quote.")
    if judgments_error:
        uncertainty.append(judgments_error)
    uncertainty.append("No numeric quality score or journal impact factor is produced; neither is a validated property of this appraisal.")

    by_design = {}
    for study in studies:
        by_design[study["design"]["label"]] = by_design.get(study["design"]["label"], 0) + 1
    domain_counts = {j: 0 for j in JUDGMENTS}
    for study in studies:
        for domain in study["domains"]:
            domain_counts[domain["judgment"]] += 1

    counts = {
        "studies": len(studies),
        "full_text_studies": sum(1 for s in studies if s["full_text_available"]),
        "abstract_only_studies": sum(1 for s in studies if not s["full_text_available"]),
        "designs": by_design,
        "domains_total": sum(len(s["domains"]) for s in studies),
        "domain_judgments": domain_counts,
        "high_risk_studies": sum(1 for s in studies if s["high_risk_domains"]),
        "not_reported_studies": sum(1 for s in studies if s["not_reported_domains"]),
        "needs_review": sum(1 for s in studies if s["needs_review"]),
        "agent_judgments_applied": applied,
    }

    if case_error:
        status = "error"
    elif not studies:
        status = "empty"
    elif any(not s["full_text_available"] or s["design"]["label"] == "unknown" for s in studies) or not pico:
        status = "partial"
    else:
        status = "ok"

    evidence = []
    for study in studies:
        for domain in study["domains"]:
            for ev in domain["evidence"]:
                evidence.append({
                    "claim": f"{study['study_id']} {domain['domain']} = {domain['judgment']}",
                    "source": str(case_path),
                    "locator": f"{study['study_id']}/{domain['domain']}@{ev.get('section','text')}+{ev.get('offset')}",
                    "quote": ev.get("quote", ""),
                })
        for item in study["reporting"]["items"]:
            if item["evidence"]:
                evidence.append({
                    "claim": f"{study['study_id']} reporting {item['item']} = reported",
                    "source": str(case_path),
                    "locator": f"{study['study_id']}/reporting/{item['item']}@{item['evidence'].get('section','text')}",
                    "quote": item["evidence"]["quote"],
                })

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill_version": VERSION,
        "status": status,
        "output_contract": None,
        "summary": "",
        "research_question": question,
        "pico": pico,
        "counts": counts,
        "studies": studies,
        "domain_summary": {j: domain_counts[j] for j in JUDGMENTS},
        "reporting_summary": {
            "mean_reporting_completeness": round(
                sum(s["reporting"]["reporting_completeness"] or 0 for s in studies) / len(studies), 4
            ) if studies else None,
            "items_not_reported": sorted({i for s in studies for i in s["reporting"]["not_reported_items"]}),
        },
        "directness_summary": {label: sum(1 for s in studies if s["directness"]["overall"] == label)
                               for label in ("direct", "partial", "indirect", "unknown")},
        "precision_summary": {label: sum(1 for s in studies if s["precision"]["precision_judgment"] == label)
                              for label in ("adequate", "limited", "very_limited", "not_reported")},
        "applicability_summary": {label: sum(1 for s in studies if s["applicability"]["judgment"] == label)
                                  for label in ("high", "moderate", "low", "unknown")},
        "confidence_summary": {label: sum(1 for s in studies if s["overall_confidence"] == label)
                               for label in CONFIDENCE},
        "not_reported": sorted({x for s in studies for x in s["not_reported"]}),
        "high_risk": sorted({x for s in studies for x in s["high_risk"]}),
        "scoring": {
            "numeric_quality_score": None,
            "impact_factor": None,
            "reason": "No validated numeric quality score or impact factor is computed; only transparent domain judgments and descriptive counts are reported.",
        },
        "rubric": {
            "version": "1.0.0",
            "judgment_scale": list(JUDGMENTS),
            "design_rubrics": {design: [d["domain"] for d in rules] for design, rules in RUBRIC.items()},
            "confidence_levels": list(CONFIDENCE),
            "definitions": {
                "not_reported": "the supplied text does not report the item; not evidence of high risk",
                "high": "explicit negative evidence in the text",
                "some_concerns": "partial or conflicting evidence",
                "low": "explicit methodological detail supporting low risk",
                "overall_confidence": "confidence in this appraisal given the available text, not a GRADE certainty rating",
            },
        },
        "evidence": evidence,
        "uncertainty": unique_keep_order(uncertainty),
        "missing": unique_keep_order(missing),
        "sources": [{
            "path": str(case_path),
            "sha256": file_sha256(case_path),
            "status": "ok" if case_path.exists() and not case_error else "missing",
            "bytes": case_path.stat().st_size if case_path.exists() else 0,
        }],
        "task_brief": norm_space(task_text)[:800],
        "task_sha256": file_sha256(task_path) if task_path.exists() else "",
        "parameters": {
            "judgment_scale": list(JUDGMENTS),
            "confidence_levels": list(CONFIDENCE),
            "evidence_required_for_low_and_high": True,
            "absence_is_not_high_risk": True,
            "numeric_quality_score": None,
        },
        "notes": "",
        "change_records": [{
            "at": now_iso(), "action": "run", "version": VERSION,
            "detail": f"studies={len(studies)} agent_judgments={applied} status={status}",
        }],
        "artifacts": [],
        "contract_compliance": {},
        "validation": {},
    }

    if case_error:
        result["uncertainty"].insert(0, case_error)
        result["missing"].insert(0, case_error)

    # Artifacts
    artifacts = []
    csv_path = out_dir / "appraisal.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["study_id", "design", "item_type", "item", "judgment_or_status",
                         "section", "quote"])
        for study in studies:
            for domain in study["domains"]:
                ev = domain["evidence"][0] if domain["evidence"] else {}
                writer.writerow([study["study_id"], study["design"]["label"], "domain",
                                 domain["domain"], domain["judgment"], ev.get("section", ""),
                                 ev.get("quote", "")])
            for item in study["reporting"]["items"]:
                ev = item.get("evidence") or {}
                writer.writerow([study["study_id"], study["design"]["label"], "reporting",
                                 item["item"], item["status"], ev.get("section", ""), ev.get("quote", "")])
            writer.writerow([study["study_id"], study["design"]["label"], "directness", "overall",
                             study["directness"]["overall"], "", study["directness"]["rationale"]])
            writer.writerow([study["study_id"], study["design"]["label"], "precision", "overall",
                             study["precision"]["precision_judgment"], "", study["precision"]["rationale"]])
            writer.writerow([study["study_id"], study["design"]["label"], "applicability", "overall",
                             study["applicability"]["judgment"], "", study["applicability"]["rationale"]])
            writer.writerow([study["study_id"], study["design"]["label"], "confidence", "overall",
                             study["overall_confidence"], "", "; ".join(study["confidence_rationale"])])
    artifacts.append({"path": str(csv_path), "kind": "text/csv", "sha256": file_sha256(csv_path)})

    md_path = out_dir / "appraisal.md"
    lines = [
        "# Research-quality appraisal",
        "",
        f"Case: `{case_id}`  |  Status: `{status}`  |  Studies: {len(studies)}",
        "",
        "> Structured appraisal of the supplied text. Not peer review, not a GRADE panel, not a clinical recommendation. "
        "`not_reported` is not high risk. No numeric quality score or impact factor is produced.",
        "",
    ]
    for study in studies:
        lines += [
            f"## {study['study_id']} — {study['title'][:100]}",
            "",
            f"Design: **{study['design']['label']}** (confidence {study['design']['confidence']:.2f}, source {study['design']['source']}); "
            f"full text: {study['full_text_available']}; overall confidence: **{study['overall_confidence']}**; "
            f"overall risk of bias: **{study['overall_risk_of_bias']}**.",
            "",
            "| Domain | Judgment | Evidence |",
            "|---|---|---|",
        ]
        for domain in study["domains"]:
            quote = domain["evidence"][0]["quote"] if domain["evidence"] else "—"
            lines.append(f"| {domain['domain']} | {domain['judgment']} | {quote[:120].replace('|', '/')} |")
        lines += [
            "",
            f"Reporting completeness: {study['reporting']['reported_items']}/{study['reporting']['applicable_items']} "
            f"({(study['reporting']['reporting_completeness'] or 0):.1%}); directness: {study['directness']['overall']}; "
            f"precision: {study['precision']['precision_judgment']}; applicability: {study['applicability']['judgment']}.",
            "",
            f"Not reported: {', '.join(study['not_reported_domains']) or 'none'}. "
            f"High risk: {', '.join(study['high_risk_domains']) or 'none'}.",
            "",
        ]
        if study["confidence_rationale"]:
            lines.append("Confidence rationale: " + "; ".join(study["confidence_rationale"]) + ".")
            lines.append("")
    lines += ["## Limits", ""] + [f"- {u}" for u in result["uncertainty"]]
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    artifacts.append({"path": str(md_path), "kind": "text/markdown", "sha256": file_sha256(md_path)})

    result["artifacts"] = artifacts
    contract = case.get("output_contract") if isinstance(case, dict) else None
    result["output_contract"], result["contract_compliance"] = apply_contract(contract, result)
    result["notes"] = (
        f"Appraised {len(studies)} study/studies: " +
        ", ".join(f"{k}={v}" for k, v in sorted(by_design.items())) +
        f"; {counts['high_risk_studies']} with at least one high-risk domain, "
        f"{counts['needs_review']} flagged for review. No numeric quality score or impact factor was produced."
    )
    result["summary"] = result["notes"]
    result["validation"] = self_check(result, studies)
    for study in studies:
        study.pop("_text", None)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Structured research-quality appraisal.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--judgments", default="", help="Optional JSON with agent domain judgments.")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    result = run(Path(args.input), Path(args.task), out_dir,
                 Path(args.judgments) if args.judgments else None)
    dump_json(result, out_dir / "result.json")
    print(json.dumps({
        "status": result["status"],
        "case_id": result["case_id"],
        "studies": result["counts"].get("studies", 0),
        "high_risk_studies": result["counts"].get("high_risk_studies", 0),
        "needs_review": result["counts"].get("needs_review", 0),
        "out": str(out_dir / "result.json"),
        "validation_ok": result.get("validation", {}).get("ok"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
