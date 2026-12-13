# Recognition evaluation

The evaluation corpus contains **60 generated flowcharts** with labeled nodes, arrows, and branch text. The 40 development cases guided detector changes. The 20 holdout cases ran after those changes were complete. [Corpus with ground truth](../evaluation/corpus.zip) · [results by diagram](../evaluation/results.json)

## Results

| Metric | Development (40) | Holdout (20) |
| --- | ---: | ---: |
| Node detection precision | 100.0% | 100.0% |
| Node detection recall | 99.6% | 99.2% |
| Node type accuracy on matched steps | 99.6% | 100.0% |
| OCR word error rate | 10.8% | 6.0% |
| Edge detection precision | 91.9% | 93.8% |
| Edge detection recall | 91.1% | 94.6% |
| Arrow direction accuracy on matched edges | 90.7% | 85.8% |
| Arrow direction accuracy on resolved matched edges | 98.9% | 100.0% |
| Branch-label accuracy | 79.7% | 87.5% |
| Diagrams requiring correction or review | 75.0% | 55.0% |
| Diagrams flagged by the recognizer | 67.5% | 50.0% |
| Median recognition time per diagram | 0.382 s | 0.369 s |

| Input condition | Development count | Holdout count | Holdout OCR word error | Holdout edge recall |
| --- | ---: | ---: | ---: | ---: |
| Digital | 6 | 4 | 0.0% | 100.0% |
| Thin lines | 6 | 4 | 0.0% | 95.0% |
| Rotated | 8 | 2 | 0.0% | 100.0% |
| Simulated scan | 6 | 4 | 5.7% | 100.0% |
| Blurred | 6 | 4 | 20.8% | 80.0% |
| Missing heads | 8 | 2 | 8.3% | 91.7% |

## Method

The generator varies five flowchart topologies, labels, system fonts, resolution artifacts, and input degradation. The corpus includes multiple endings, shared connectors, retry loops, crossing lines, approximate scan noise, blur, small rotations, and intentionally missing arrowheads. Ground truth records intentionally missing head marks separately from the intended relationships.

- Node matching uses image position after alignment, independent of OCR text. Word error rate counts word insertions, deletions, and substitutions, including text from missed nodes.
- Edge detection matches endpoint pairs before comparing direction. The first direction metric treats unresolved direction as an error. The resolved-only metric scores matches the recognizer confidently oriented.
- Branch labels are matched on the expected branch after case normalization and tokenization. Missing labels count as errors.
- The correction or review rate includes recognition warnings and discrepancies against ground truth. The flagging rate reports diagrams receiving recognition warnings.
- Recognition timing covers the local Python pipeline and OCR. It excludes upload, network latency, and human edits.

## Workflow verification

Playwright tests cover two previously unseen uploads, including a branching graph with a missing arrowhead. The tests verify that a manual choice appears in JSON with its edit history, in the plain-text branch instructions, and in the offline HTML branch relationships. They also check that a saved edit survives reopening its guest project link.

This corpus uses controlled synthetic inputs and simulated scans. Field accuracy on actual paper scans, timed human correction trials, and recruited keyboard and screen-reader usability studies remain unmeasured. [Accessibility test notes](accessibility.md)
