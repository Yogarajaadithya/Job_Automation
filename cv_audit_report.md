# Cuneiform Sign Detection and Classification using Faster R-CNN

## Verified Stack

The repository uses Python notebooks with `pandas`, `numpy`, `torch`, `torchvision`, `pycocotools`, `Pillow`, `matplotlib`, `seaborn`, `scikit-learn`, `tqdm`, `requests`, `pickle`, `json`, `ast`, `pathlib`, `shutil`, and `os`. CUDA was available at runtime. I did not find `requirements.txt`, `environment.yml`, or `pyproject.toml`, so no pinned package versions were available to verify.

Evidence: [modelling.ipynb](modelling.ipynb#L10-L39), [train_test.ipynb](train_test.ipynb#L1-L18), [reformat_csv_files.ipynb](reformat_csv_files.ipynb#L1-L82), [download_images.ipynb](download_images.ipynb#L1-L145), [eda.ipynb](eda.ipynb#L1-L121), and [modelling.ipynb](modelling.ipynb#L49-L50).

## Quantifiable Facts

| metric | exact value | file/line where found | confidence |
|---|---:|---|---|
| Training device | cuda | [modelling.ipynb](modelling.ipynb#L49-L50) and [modelling.ipynb](modelling.ipynb#L68) | High |
| Train/test split | 80/20 with `random_state=42` | [train_test.ipynb](train_test.ipynb#L10-L110) | High |
| Train COCO set | 90 images, 2,923 annotations, 30 categories | [train_with_size_fixed.json](train_with_size_fixed.json) and [train_test.ipynb](train_test.ipynb#L10-L110) | High |
| Test COCO set | 23 images, 818 annotations, 30 categories | [test_with_size_fixed.json](test_with_size_fixed.json) and [train_test.ipynb](train_test.ipynb#L10-L110) | High |
| Preprocessed segment file | 469 data rows, 7 columns | [reformat_csv_files.ipynb](reformat_csv_files.ipynb#L10-L82) and [71_segments.csv](71_segments.csv) | High |
| Preprocessed annotation file | 6,754 data rows, 8 columns | [reformat_csv_files.ipynb](reformat_csv_files.ipynb#L10-L82) and [bbox_71_annotations.csv](bbox_71_annotations.csv) | High |
| Top-30 annotation file | 3,741 data rows, 9 columns | [top30_annotations.csv](top30_annotations.csv) | High |
| Label map | 31 entries total, including background | [modelling.ipynb](modelling.ipynb#L359-L362) | High |
| Training config | 50 epochs, batch size 2, SGD lr 0.001, momentum 0.9, weight_decay 0.0005 | [modelling.ipynb](modelling.ipynb#L211-L278) and [modelling.ipynb](modelling.ipynb#L129-L142) | High |
| Anchor configuration | 5 anchor sizes: 45, 87, 60, 70, 148; 5 aspect ratios: 1.07, 0.62, 0.67, 1.19, 0.72 | [modelling.ipynb](modelling.ipynb#L162-L173) | High |
| Test predictions saved | 1,592 detection records | [modelling.ipynb](modelling.ipynb#L468-L493) and [predictions.json](predictions.json) | High |
| COCO mAP | 0.068 | [modelling.ipynb](modelling.ipynb#L921-L954) | High |
| AP at IoU 0.50 | 0.123 | [modelling.ipynb](modelling.ipynb#L921-L954) | High |
| AR at maxDets=100 | 0.149 | [modelling.ipynb](modelling.ipynb#L921-L954) | High |
| Image download result | 30 successful, 4 failed | [download_images.ipynb](download_images.ipynb#L111-L112) | High |

## Candidate CV Bullets

1. I built a preprocessing pipeline that merged segment and annotation CSVs, removed unassigned segments and duplicate non-train entries, and exported 469 segment rows plus 6,754 annotation rows for modeling. Evidence: [reformat_csv_files.ipynb](reformat_csv_files.ipynb#L10-L82), [71_segments.csv](71_segments.csv), [bbox_71_annotations.csv](bbox_71_annotations.csv).

2. I converted the annotated corpus into COCO format and split it into 90 training images and 23 test images, with 2,923 training annotations and 818 test annotations across 30 classes. Evidence: [train_test.ipynb](train_test.ipynb#L10-L110), [train_with_size_fixed.json](train_with_size_fixed.json), [test_with_size_fixed.json](test_with_size_fixed.json).

3. I trained a Faster R-CNN ResNet-50 FPN detector for 50 epochs using 2-image batches, SGD with lr 0.001, momentum 0.9, weight decay 0.0005, and a custom 5-anchor setup tuned to sign sizes. Evidence: [modelling.ipynb](modelling.ipynb#L162-L173), [modelling.ipynb](modelling.ipynb#L211-L278).

4. I evaluated the detector on the 23-image test set and recorded COCO performance of 0.068 mAP, 0.123 AP at IoU 0.50, and 0.149 AR at maxDets=100. Evidence: [modelling.ipynb](modelling.ipynb#L921-L954).

5. I generated 1,592 prediction records in `predictions.json` and used them to visualize detections and run COCO evaluation end to end. Evidence: [modelling.ipynb](modelling.ipynb#L468-L493), [predictions.json](predictions.json).

6. I built the image download notebook for the test collection and tracked 30 successful downloads against 4 failures, which made the downstream test set reproducible. Evidence: [download_images.ipynb](download_images.ipynb#L111-L112).

## What I Could Not Verify

- Exact package versions, because no `requirements.txt`, `environment.yml`, or `pyproject.toml` is present.
- Git commit history or authorship, because the workspace is not a git repository here.
- Epoch-by-epoch train and validation loss values, because no saved execution output for the training loop was present.
- A per-class AP table, because only the aggregate COCO summary was persisted in notebook output.
- Pipeline/DAG/scheduler code or dashboard code, because none was present in the repo.
- The README-style claim of 251 unique signs, 270 augmented images, and 71 images turning into 118 images was not independently reproduced from saved outputs. Treat as claim only.
- The README-style claim of 38 correct train and 33 correct test downloads was not reproduced in an executable output file. Treat as claim only.

## Suggested Improvements

- Save a metrics artifact after training with epoch, train loss, val loss, mAP, AP50, and AR so the resume can cite a single source file.
- Export the per-class AP table to CSV or JSON so the class-wise result is directly verifiable.
- Add a dataset audit notebook that prints total images, class counts, annotation counts, and file counts from the raw data.
- Save the exact train/test image IDs and random seed used for the split so the 90/23 split is fully reproducible.
- Add a `requirements.txt` or `environment.yml` to pin the stack and make the toolchain audit-ready.
- Record wall-clock training time and hardware details to strengthen the performance story.