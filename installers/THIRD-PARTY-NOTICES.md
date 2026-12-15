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


Notes Helper
------------
Notes Helper itself: Copyright (c) 2026 Insomniac0816. MIT License, in the `LICENSE` file of
its source repository: https://github.com/Insomniac0816/NotesHelper
