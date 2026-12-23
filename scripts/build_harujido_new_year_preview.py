#!/usr/bin/env python3
"""Export exactly three pages of the fixed fictional report for /2027.

Offline only. Chromium, DE440s, PDFium and Pillow are not web dependencies.
Never take a customer's PDF or profile as input.
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import build_harujido_new_year_pdf as report


def export(output, ephemeris):
    import pypdfium2

    profile = dict(report.SAMPLES)["sample-02-seojun"]
    bundle = report.assemble_new_year_report(profile, ephemeris=ephemeris)
    # Use precisely the source sheets for the accessible, reflowable text.
    sheets = {1: report._cover(bundle, False), 2: report._overview(bundle), 11: report._months(bundle)}
    html = report.render_new_year_html(bundle)
    pages = html.split('<section class="sheet')[1:]
    if (bundle["seun"]["source"] != "skyfield-de440s" or len(pages) != 14
            or any(not ('<section class="sheet' + pages[n - 1]).startswith(sheet) for n, sheet in sheets.items())):
        raise ValueError("Check the ephemeris and sample sheets")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "synthetic.pdf"
        report.render_pdf_from_html(html, path)
        report.validate_pdf_bytes(path.read_bytes(), bundle["profile"], min_pages=14, max_pages=14)
        output.mkdir(parents=True, exist_ok=True)
        with pypdfium2.PdfDocument(path) as pdf:
            for number, sheet in sheets.items():
                page = pdf[number - 1]
                try:
                    # One light thumbnail per sheet, then a lossless full-size render on demand.
                    for prefix, scale in (("thumb", 0.65), ("page", 2.5)):
                        bitmap = page.render(scale=scale)
                        try:
                            image = bitmap.to_pil()
                            image.save(output / f"{prefix}-{number}.webp", lossless=prefix == "page",
                                       quality=84, method=6)
                        finally:
                            bitmap.close()
                finally:
                    page.close()
                # The cover's title sits under the campaign heading on the web.
                sheet = sheet.replace("<h1>", "<h2>").replace("</h1>", "</h2>")
                (output / f"text-{number}.html").write_text(sheet.strip() + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ephemeris", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=report.STATIC / "2027")
    options = parser.parse_args()
    export(options.output, options.ephemeris)


if __name__ == "__main__":
    main()
