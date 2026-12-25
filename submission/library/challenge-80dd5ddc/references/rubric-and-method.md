# Versioned KB QA Governance & Citation Reference (v5.0)

1. **6-Dim Manifest & Runnable CLI**: `toolkit.py build-kb` creates `manifest_6dim.json`/`.csv`, `kb_index.json`, and standalone `/app/output/search_kb.py`.
2. **Version & Alias Governance**: Read administrative version notes first; default to canonical active version; cite superseded versions only when explicitly requested.
3. **4-Tier Uncertainty Gating**: `answered_verified`, `conflicting_evidence` (quote both sides with `CF###`), `partial_or_restricted`, `not_in_library` (0 citations, confidence 0.0).
