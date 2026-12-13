# Recognition evaluation

The original corpus contains **60 generated flowcharts** with labeled nodes, arrows, and branch text. The 40 development cases and 20 holdout cases are unchanged. The seven additional regression diagrams exercise unusual dimensions, annotations, and layouts. [Original corpus](../evaluation/corpus.zip) · [machine-readable results](../evaluation/results.json) · [extended case generator](../backend/complex_cases.py)

## Original corpus

| Metric | Development (40) | Holdout (20) | Previous holdout |
| --- | ---: | ---: | ---: |
| Node detection precision | 100.0% | 100.0% | 100.0% |
| Node detection recall | 100.0% | 100.0% | 99.2% |
| Node type accuracy on matched steps | 98.8% | 99.2% | 100.0% |
| OCR word error rate | 9.4% | 4.4% | 6.0% |
| Edge detection precision | 90.7% | 91.2% | 93.8% |
| Edge detection recall | 92.0% | 92.9% | 94.6% |
| Arrow direction accuracy on matched edges | 88.3% | 92.3% | 85.8% |
| Arrow direction accuracy on resolved matched edges | 98.4% | 99.0% | 100.0% |
| Branch-label accuracy | 79.7% | 84.4% | 87.5% |
| Diagrams requiring correction or review | 65.0% | 40.0% | 55.0% |
| Diagrams flagged by the recognizer | 57.5% | 35.0% | 50.0% |
| Median recognition time per diagram | 0.392 s | 0.367 s | 0.369 s |

The current pipeline read more of the text correctly, established direction for more matching edges, and reduced the number of diagrams requiring review. Connection recall, precision, and branch-label accuracy declined on this original holdout.

## Extended regression cases

| Case | Image dimensions | Steps recovered | Directed connections recovered | Previous directed connections |
| --- | --- | ---: | ---: | ---: |
| Wide workflow | 5,940 × 520 | 28/28 | 27/27 | 0/27 |
| Tall workflow | 505 × 6,120 | 39/39 | 38/38 | 0/38 |
| Annotated branches | 1,380 × 1,150 | 6/6 | 6/6 | 3/6 |
| Swimlanes | 1,380 × 1,160 | 4/4 | 3/3 | 3/3 |
| Shared trunk | 1,050 × 970 | 5/5 | 5/5 | 4/5 |
| Small raster | 244 × 284 | 3/3 | 2/2 | 1/2 |
| Mixed symbols | 1,480 × 780 | 5/5 | 4/4 | 1/4 |

The extended cases also matched all five planted annotation lines and headings, plus all four multiword branch phrases. These cases were used during development.

## Method

The generator varies five flowchart topologies, labels, system fonts, resolution artifacts, and input degradation. The corpus includes multiple endings, shared connectors, retry loops, crossing lines, approximate scan noise, blur, small rotations, and intentionally missing arrowheads. Ground truth records intentionally missing head marks separately from the intended relationships.

- Node matching uses image position after alignment, independent of OCR text. Word error rate counts word insertions, deletions, and substitutions, including text from missed nodes.
- Edge detection matches endpoint pairs before comparing direction. The first direction metric treats unresolved direction as an error. The resolved-only metric scores matches the recognizer confidently oriented.
- Branch labels are matched on the expected branch after case normalization and tokenization. Missing labels count as errors.
- The correction or review rate includes recognition warnings and discrepancies against ground truth. The flagging rate reports diagrams receiving recognition warnings.
- Recognition timing covers the local Python pipeline and OCR. It excludes upload, network latency, and human edits.

## Workflow verification

Playwright tests cover unseen raster uploads, WebP annotation editing and HTML export, and keyboard search and zoom on a wide original. The offline export is exercised with the browser disconnected. Backend tests cover dashed connectors, shared trunks, swimlanes, document and data-store symbols, and embedded PDF text.

The generated corpus uses controlled synthetic inputs and simulated scans. Accuracy on actual paper scans, native screen-reader walkthroughs, and timed human correction trials remain unmeasured. [Accessibility test notes](accessibility.md)
