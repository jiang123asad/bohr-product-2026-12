# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` is invented for pipeline testing. Papers, venues and
citation counts are synthetic.

## Corpus

12 papers, 2018–2025. Early period 2018–2021, late period 2022–2025.

## Themes

| ID | Label | Papers | Early | Late | Status |
|---|---|---|---|---|---|
| soil-carbon | Biochar and soil carbon | 6 | 3 | 3 | stable |
| machine-learning | Machine learning prediction | 4 | 0 | 4 | emerging |
| isotope | Isotope tracing | 2 | 2 | 0 | declining |

- Soil-carbon papers: P1, P2, P4, P6, P8, P10.
- Machine-learning papers: P5, P7, P9, P11.
- Isotope papers: P3, P12.

## Year counts

2018: 1; 2019: 2; 2020: 1; 2021: 1; 2022: 2; 2023: 2; 2024: 2; 2025: 1.
Total 12.

## Methods

`field_experiment` 5, `ml_model` 4, `isotope_tracer` 2, `meta_analysis` 1,
`review` 1. Largest shift: `ml_model` 0 → 4.

## Representatives

| Theme | Paper | Criterion |
|---|---|---|
| soil-carbon | P1 | earliest |
| soil-carbon | P10 | latest |
| soil-carbon | P2 | most cited |
| machine-learning | P5 | earliest + most cited |
| machine-learning | P11 | latest |
| isotope | P3 | earliest |
| isotope | P12 | latest + most cited |

## Claims

Six claims: corpus size, three theme shares, one method shift, one corpus gap.

The isotope gap claim says the gap is in the supplied corpus, not evidence that
the topic is absent from the field. No claim is `field_wide`.

## Not covered

No live search, no field-wide prevalence, no citation network, no forecast, no
causal explanation, no significance test, no official score. Those belong to the
platform's fixed cases.
