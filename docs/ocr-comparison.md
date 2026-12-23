# OCR engines compared (task 8.4)

Measured on 2026-12-23, on Windows 11 with a Ryzen 7 7435HS, 4 threads, no GPU. Everything ran
in a separate environment: nothing here is a dependency of the app until one is chosen.

## The options
- **A. PP-OCR models on ONNX Runtime.** The same models as B, run by a small module of our own
  (NumPy for the steps before and after the models: finding the lines, cutting them out,
  turning the result into text). The prototype is about 100 lines. Adds `onnxruntime` and
  `numpy`, and two model files (31 MB).
- **B. RapidOCR** (`rapidocr` 3.10.1), which brings OpenCV, Shapely, Pillow, `requests`,
  OmegaConf and more.
- **C. Tesseract** (`tesserocr` 2.13.0) with the `tessdata_fast` files for English, Simplified
  and Traditional Chinese.

A and B use PP-OCRv6 "small": one model for English, Simplified and Traditional Chinese, so the
student never picks a language. Tesseract must be told the language.

## Accuracy
Pages with known text were drawn as pictures. "Poor scan" is the same page tilted 0.8°, blurred,
noisy and saved as a low-quality JPEG. Chinese is the share of characters found. English is the
share of whole words right, so a missing space counts as an error.

| Pages | A | B | C |
|---|---|---|---|
| Traditional Chinese (4 pages) | 99.9% | 99.8% | 83.8% |
| Traditional Chinese, poor scan | 99.6% | 99.6% | 95.1% |
| Simplified Chinese (1 made-up page) | 99.6% | 99.6% | 97.8% |
| Simplified Chinese, poor scan | 99.6% | 98.9% | 96.4% |
| English handout (3 dense pages) | 98.4% | 97.0% | 90.8% |
| English handout, poor scan | 97.9% | 95.1% | 89.6% |
| English slides (4 slides) | 100.0% | 99.8% | 98.0% |
| English slides, poor scan | 100.0% | 99.1% | 98.1% |

On five slides of a real scanned lecture, read by eye: A and B got every title and nearly all of
the text, including code. C missed three of the five titles (two over a photo) and most of the
code on a dark background.

The sample is small, so a difference of 1 or 2 points between A and B means nothing. The gap to
C is real.

## Speed (seconds a page, first two pages of each set)

| Pages | A | B | C |
|---|---|---|---|
| Slides | 1.1 | 1.0 | 0.3 |
| Simplified Chinese page | 1.3 | 1.1 | 0.9 |
| Traditional Chinese page | 3.1 | 2.9 | 2.9 |
| Dense English handout | 4.1 | 3.5 | 1.6 |

A 54-slide scan should take about a minute with A or B on this PC, and longer on a slow laptop.

## Size
Library and model files only, compressed with LZMA, as the installer does. The 1.2.0 installer
is 30 MB.

| | A | B | C |
|---|---|---|---|
| Added to the installer | about 43 MB | about 65 MB (78 with FFmpeg) | about 21 MB |
| Added on disk | about 106 MB | about 204 MB (245 with FFmpeg) | about 67 MB |

These figures use ONNX Runtime 1.32. With 1.23.2, the version to pin, A adds about 95 MB on disk
(ONNX Runtime 35, NumPy 29, models 31). The installed 1.2.0 app is about 95 MB, so it would
roughly double, to about 190 to 200 MB.

## Licences

| | Result |
|---|---|
| PP-OCRv6 models (A, B) | Apache-2.0 |
| ONNX Runtime (A, B) | MIT |
| NumPy (A, B) | BSD-3-Clause; its Windows package includes the GCC runtime (GPL-3.0 with the GCC Runtime Library Exception, which allows any licence for the app) |
| RapidOCR (B) | Apache-2.0 |
| OpenCV (B) | Apache-2.0, but its package includes FFmpeg (LGPL): leave that file out |
| Shapely (B) | BSD-3-Clause, but includes GEOS (LGPL) |
| Tesseract and its language files (C) | Apache-2.0; `tesserocr` is MIT |
| Libraries inside the `tesserocr` package (C) | about 25, including libiconv (LGPL), libcurl and OpenSSL |

No AGPL library was found in any option, and no GPL one without such an exception. The project rule
is to avoid GPL runtime libraries, so the GCC runtime inside NumPy needs the user's OK (A and B).
PyInstaller's bootloader, already shipped, is GPL with an exception too.

## Network and telemetry
The app must make no network calls.

- **ONNX Runtime (A, B)**: its macOS packages from 1.29 on contain an uploader that sends usage
  events to Microsoft, on by default. It was found in 1.29.0, 1.30.0, 1.31.0 and 1.32.0, and not
  in 1.23.2, 1.24.4 or 1.27.0 (1.28 was not checked). No Windows package checked contains it, but
  they do write Windows trace events, which Windows itself may collect.
  So: **pin 1.23.2**, call `disable_telemetry_events()` at start, and add a test that fails if
  the version changes. 1.23.2 is also the last version for Intel Macs on Python 3.12. It gave the
  same accuracy as 1.32 on the five sets it was run on.
- **RapidOCR (B)**: its three default models are in the package, but it downloads any other
  model or dictionary it is asked for.
- **Tesseract (C)**: its package includes libcurl, which can open files from the web.

## Recommendation
**A.** It is as accurate as RapidOCR, about 22 MB smaller to install, brings in no OpenCV and has
no code that downloads anything. The cost is that we maintain the steps around the models
ourselves, with tests. Tesseract is the smallest, but it is clearly weaker on slides with
photos or dark code boxes and on Chinese, and it needs a language choice.

The two model files (31 MB) would be kept in the repository, so that a build never downloads them.

## Decision
Option A, approved by the user on 2026-12-23.

Built and measured the same day: the installed Windows app is 192 MB (1.2.0: 95 MB) and its installer
72 MB (30 MB).
