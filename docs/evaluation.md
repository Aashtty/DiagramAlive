# Recognition evaluation

The corpus contains 60 generated flowcharts with labeled steps, arrow endpoints, directions, and branch text. The 40 development diagrams and 20 held-out diagrams use the original saved images and labels. Seven additional cases exercise extreme dimensions, annotations, shared connectors, and unusual symbols. [Corpus archive](../evaluation/corpus.zip) · [Machine-readable results](../evaluation/results.json)

## Results on the saved corpus

| Metric | Development (40) | Holdout (20) |
| --- | ---: | ---: |
| Step precision | 100.0% | 100.0% |
| Step recall | 100.0% | 100.0% |
| Step type accuracy on matched steps | 98.8% | 99.2% |
| OCR word error rate | 9.4% | 4.4% |
| Edge precision | 91.1% | 91.2% |
| Edge recall | 91.5% | 92.9% |
| Direction accuracy on matched edges | 88.3% | 92.3% |
| Direction accuracy on resolved matched edges | 98.4% | 99.0% |
| Branch-label accuracy | 79.7% | 84.4% |
| Diagrams requiring correction or review | 65.0% | 40.0% |
| Diagrams flagged by the recognizer | 57.5% | 35.0% |
| Median local recognition time | 0.544 s | 0.491 s |

The holdout includes deliberate ambiguity such as missing arrowheads. The review rate reflects both recognition warnings and discrepancies against ground truth. Use these scores to compare versions on the same generated inputs. Accuracy on real paper scans and timed human correction are separate measurements.

## Extended cases

| Case | Image dimensions | Steps recovered | Directed connections recovered |
| --- | ---: | ---: | ---: |
| Wide workflow | 5,940 × 520 | 28/28 | 27/27 |
| Tall workflow | 505 × 6,120 | 39/39 | 38/38 |
| Annotated branches | 1,380 × 1,150 | 6/6 | 6/6 |
| Swimlanes | 1,380 × 1,160 | 4/4 | 3/3 |
| Shared trunk | 1,050 × 970 | 5/5 | 5/5 |
| Small raster | 244 × 284 | 3/3 | 2/2 |
| Mixed symbols | 1,480 × 780 | 5/5 | 4/4 |

These development cases matched all five planted annotation lines and headings and all four multiword branch phrases. A separate backend regression checks a compact diagram in which two inputs merge onto a shared line and then split into two destinations. It verifies all four directed relationships and guards against connecting the sibling branches. [Extended case generator](../backend/complex_cases.py) · [Recognition tests](../backend/test_recognition.py)

## Scoring

- Step matching uses image location after registration. OCR word error rate includes insertions, deletions, and substitutions.
- Edge precision and recall match endpoint pairs. Direction accuracy on matched edges counts unresolved direction as an error. The resolved-only score uses edges for which the recognizer chose a direction.
- Branch labels are compared on the expected connection after text normalization. Missing labels count as errors.
- Recognition time covers the Python pipeline from image input to assembled graph. The recorded run used CPU thinning on an Apple M5 with Python 3.15.2, OpenCV 5.1.0, NumPy 2.5.5, and Tesseract 5.5.5. [Separate CPU and OpenCL benchmarks](opencl.md)

## Reproduce

Run this from the repository root after local setup. The evaluator reads the saved archive and writes a separate JSON report.

```sh
DIAGRAMALIVE_THIN_BACKEND=cpu OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 \
  npm run evaluate -- --corpus evaluation/corpus.zip --split all --skip-archive \
  --output /tmp/diagramalive-evaluation
```

The Playwright suite covers real uploads, direct step and arrow edits, guest-link reopening, keyboard navigation, and offline HTML export. [Browser tests](../tests/workspace.spec.ts) · [Accessibility test notes](accessibility.md)
