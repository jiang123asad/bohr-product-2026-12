# 6-Dimension Library Organization, Deduplication & Rollback Reference (v5.0)

1. **6 Mandatory Dimensions**: File types, verbatim metadata (never guessed), directory hierarchy, 3-tier conservative duplicates, version lineage respecting admin notes, and POSIX permissions/provenance/aliases.
2. **Real Reversible Materialization**: `toolkit.py materialize --map /app/work/rename_plan.json` copies readable files into `/app/output/organized_library/` with SHA-256 verification and emits standalone `rollback_and_apply.py` (`--verify` & `--rollback`).
3. **Quarantine & Recovery**: Encrypted/corrupted/restricted files enter `skipped_or_quarantined` with concrete recovery instructions — never silently skipped or marked completed.
