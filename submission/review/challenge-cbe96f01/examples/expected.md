# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` and `examples/fixtures/` are invented. The manuscript,
references, quotes and DOIs are synthetic.

## Checks

| Claim | Citation | Ref | Status | Reason | Basis |
|---|---|---|---|---|---|
| K1 18% increase | [1] | R1 | supported | verbatim full-text passage | full_text |
| K2 consistently increases | [2] | R2 | contradicted | direction conflict | full_text |
| K3 meta-analysis 12% | [3] | R3 | supported | abstract passage | abstract |
| K4 20% in all soils | [4] | R4 | unverifiable | no text available | title_only |
| K5 reduces SOC | [5] | R5 | not_found | outcome mismatch (DOC) | full_text |
| K6 well established | [6] | — | unverifiable | reference missing | — |
| K7 universal | [7] | R7 | unverifiable | retracted reference | full_text |
| K8 all soil types | [1] | R1 | partially_supported | scope overreach | full_text |

Counts: 8 claims, 8 citations, 8 references; 2 supported, 1 partial, 1
contradicted, 1 not found, 3 unverifiable.

## Keys

- K1 quote: “Biochar increased soil organic carbon by 18% in a temperate field
  trial (p = 0.02).” at `R1#p1/§Results/¶1/s1`.
- K2 is a contradiction, not `not_found`, because R2 reports the same outcome
  (SOC) with a null direction.
- K5 is `not_found`, not a contradiction, because R5's outcome is dissolved
  organic carbon leaching, not SOC.
- K4 is not supported from its title.
- K7 is not used as support despite a matching sentence, because it is retracted.

## Integrity

- Dangling: K6 / marker 6.
- Uncited: R6, R1b.
- Duplicate: R1 and R1b share DOI `10.5555/fc.001`.
- Retracted: R7.

Overall status: `partial` because contradictions/unverifiable/dangling/uncited/
duplicates exist.

## Not covered

No live search, no full-text retrieval, no plagiarism or image check, no
statistical review, no official score or baseline comparison.
