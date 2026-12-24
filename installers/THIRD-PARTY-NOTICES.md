Notes Helper: third-party notices
==================================

Notes Helper bundles the open-source software below. The full licence texts are in this
`licenses` folder, next to this file. On Windows that is the install folder; on macOS it is
inside the app, at `Notes Helper.app/Contents/Resources/licenses`.

Notes Helper makes no network calls. None of these components is used to contact any server.


Qt 6 and Qt for Python (PySide6, Shiboken6)
-------------------------------------------
Copyright (C) The Qt Company Ltd. and other contributors.
Used under the GNU Lesser General Public License version 3 (`LGPL-3.0.txt`, which builds on
the GNU General Public License version 3, `GPL-3.0.txt`).

- The Qt and PySide6 libraries are separate shared libraries (`.dll` files on Windows; `.dylib`
  files and frameworks on macOS) that the app loads at run time. You may replace them with
  compatible versions you have modified or built yourself.
- They are unmodified builds from the PySide6 wheels on PyPI, version 6.12.1. The source code
  is at https://download.qt.io/official_releases/QtForPython/ and https://code.qt.io/ (Qt
  itself at https://download.qt.io/official_releases/qt/). The developer will also provide it
  on request.
- Qt includes third-party code under its own permissive licences (for example zlib, libpng,
  libjpeg-turbo, FreeType, HarfBuzz, PCRE2 and libwebp). See
  https://doc.qt.io/qt-6/licenses-used-in-qt.html. The SPDX files in `pyside6-essentials/sboms`
  and `shiboken6/sboms` list the build.

Used plugins: Windows or Cocoa platform, image formats (GIF, WebP, SVG, JPEG, ICO), the SVG
icon engine, and the styles and TLS plugins that Qt loads by default.


pypdfium2 and PDFium
--------------------
pypdfium2: Copyright geisserml and contributors, Apache License 2.0 or BSD 3-Clause.
PDFium: Copyright The PDFium Authors, BSD 3-Clause, with third-party parts (FreeType, libjpeg-turbo,
OpenJPEG, Little CMS, libpng, libtiff, zlib, ICU, Abseil, fast_float, simdutf and others) under
their own licences. pdfium-binaries: Copyright Benoit Blanchon, MIT.
All texts are in the `pypdfium2/licenses` folder.


PyYAML
------
PyYAML reads base16 and base24 colour schemes for Import theme (Settings > Appearance > Style).
Copyright (c) 2017-2021 Ingy döt Net, Copyright (c) 2006-2016 Kirill Simonov. MIT License; the
text is in the `pyyaml` folder.


ziamath, ziafont and latex2mathml
---------------------------------
They draw typed equations (LaTeX turned into MathML, then into a picture).
ziamath and ziafont: Copyright (c) 2021-2025 Collin J. Delker, MIT License; the texts are in the
`ziamath` and `ziafont` folders. latex2mathml: Copyright (c) 2016 Ronie Martinez, MIT License;
the text is in the `latex2mathml` folder. latex2mathml's symbol table, `unimathsymbols.txt`
(inside the app's `latex2mathml` folder), is Copyright 2011 Günter Milde, distributed unmodified
under the LaTeX Project Public License 1.3, as its first lines say. ziamath also ships its own
copy of STIX Two Math (`ziamath/fonts`), under the SIL Open Font License 1.1 described below.


fsrs and typing-extensions
--------------------------
fsrs works out when a flashcard comes back. Copyright (c) 2022 Open Spaced Repetition, MIT License;
the text is in the `fsrs` folder. It uses typing-extensions, under the Python Software Foundation
License; the text is in the `typing-extensions` folder.


ONNX Runtime
------------
It runs the models that read the text in scanned pages, on this computer only. Version 1.23.2,
unmodified. Copyright (c) Microsoft Corporation, MIT License; the text, and the notices of the
software inside it, are in the `onnxruntime` folder. Notes Helper turns off the trace events that
its Windows build can write.


OCR models (PP-OCRv6)
---------------------
`PP-OCRv6_det_small.onnx` and `PP-OCRv6_rec_small.onnx` find and read text. Copyright (c)
PaddlePaddle Authors (https://github.com/PaddlePaddle/PaddleOCR), unmodified, as packaged by
RapidOCR (https://github.com/RapidAI/RapidOCR). Apache License 2.0; the text is `LICENSE.txt`,
next to the models in the app's `notes_helper/importer/models` folder (inside `_internal` on
Windows).


NumPy
-----
Copyright (c) NumPy Developers. BSD 3-Clause; the texts are in the `numpy` folder. Its packages
include OpenBLAS and LAPACK (BSD) and, in some builds, the GCC runtime library, which is under the
GNU General Public License version 3 with the GCC Runtime Library Exception. That exception
lets it be used in programs under any licence.


STIX Two fonts
--------------
STIX Two Math and STIX Two Text Italic draw formulas. Copyright 2001-2021 The STIX Fonts Project
Authors (https://github.com/stipub/stixfonts), version 2.13 b171, unmodified. SIL Open Font
License 1.1; the text is `STIX-OFL.txt`, next to the font files in the app's
`notes_helper/ui/assets/fonts` folder (inside `_internal` on Windows).


Python
------
Python 3.12, Copyright (c) Python Software Foundation. PSF License Agreement, in
`Python-LICENSE.txt`. Parts of the Python standard library bundle other software (for example
SQLite, public domain; libffi, MIT; zlib; expat, MIT; bzip2; xz), as that file describes.


PyInstaller bootloader
----------------------
The small program that starts the app is PyInstaller's bootloader. Copyright (c) PyInstaller
Development Team. GNU General Public License version 2 with a special exception that lets it be
used in programs under any licence. See `pyinstaller/` for the text.


Microsoft Visual C++ runtime (Windows only)
-------------------------------------------
`msvcp140.dll`, `vcruntime140.dll` and related files come from the Microsoft Visual C++
Redistributable, which Microsoft allows to be distributed with applications.


Colour schemes
--------------
Some of the app's styles and accents (Settings > Appearance) use colours from these schemes,
mapped to the app's colours by hand and adjusted where text needed more contrast. Each is
used under the MIT License, below.

- Rosé Pine (Main and Dawn), for the Sakura style. Copyright (c) mvllow.
  https://github.com/rose-pine/rose-pine-palette
- Kanagawa (Wave and Lotus), for the Kanagawa style. Copyright (c) 2021 Tommaso Laurenzi.
  https://github.com/rebelot/kanagawa.nvim
- Catppuccin (Mocha and Latte), for the named accents.
  Copyright (c) 2021 Catppuccin. https://github.com/catppuccin/palette
- Flexoki (Dark and Light), for the Terminal style. Copyright (c) 2023 Steph Ango.
  https://github.com/kepano/flexoki

The MIT License, as it applies to each scheme above with its copyright line:

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.


Notes Helper
------------
Notes Helper itself: Copyright (c) 2026 Insomniac0816. MIT License, in the `LICENSE` file of
its source repository: https://github.com/Insomniac0816/NotesHelper
