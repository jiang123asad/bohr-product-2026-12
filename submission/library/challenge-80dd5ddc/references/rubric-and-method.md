# Versioned KB QA Governance & Citation Reference (v4.0)

1. **6-Dimension Library Governance**: `toolkit.py build-kb` builds `/app/output/manifest_6dim.json` & `.csv` covering file types, metadata, directory hierarchy, byte duplicates, version chains, and POSIX permissions/provenance, plus installs standalone `/app/output/search_kb.py`.
2. **Exact Locator Format**: `<file_id>#<version>/p<page>/§<section>/¶<paragraph>/L<start>-L<end>` paired with an exact verbatim substring verified against `/app/work/text_cache/`.
3. **4-Tier Uncertainty & Conflict Policy**:
   - `answered_verified`: verbatim support in canonical version.
   - `conflicting_evidence`: both sides quoted verbatim with `CF###`, never silently adjudicated.
   - `partial_or_restricted`: explicit disclosure of unreadable/encrypted/permission-blocked files.
   - `not_in_library`: zero citations, confidence `0.0`, explicit list of missing concepts and checked scope.
