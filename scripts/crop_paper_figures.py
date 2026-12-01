"""Crop original, CC BY 4.0 figures for the research blog.

Usage: python scripts/crop_paper_figures.py [--picachu-pdf PATH] [--mx-like-pdf PATH]
If no local PDFs are specified, fetch the public author/arXiv versions.
Only the selected original figure regions are rendered; no diagrams are redrawn.
"""
import argparse
import re
import tempfile
import time
import urllib.request
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
# Coordinates refer to the 612 x 792 pt PDF page, in top-left origin.
PAPERS = {
    "picachu": {
        "urls": [
            "https://www.saiqianzhang.com/gallery/CGRA_For_Nonlinear_Ops.pdf",
        ],
        "pages": 17,
        "title": "PICACHU",
        "figures": {
            1: (2, (53, 334, 297, 457)),
            2: (3, (65, 70, 550, 193)),
            4: (7, (64, 71, 550, 243)),
            5: (8, (64, 71, 550, 234)),
            7: (11, (61, 80, 554, 265)),
            8: (11, (318, 358, 558, 437)),
        },
    },
    "mx-like": {
        "urls": [
            "https://arxiv.org/pdf/2610.26083v1",
            "https://export.arxiv.org/pdf/2610.26083v1",
        ],
        "pages": 8,
        "title": "MX-like Tensor Core",
        "figures": {
            1: (1, (315, 245, 560, 357)),
            2: (3, (52, 80, 297, 195)),
            3: (5, (52, 80, 560, 246)),
            4: (5, (52, 287, 297, 432)),
            5: (6, (52, 80, 297, 340)),
            6: (7, (52, 80, 560, 260)),
        },
    },
}

def fetch_pdf(urls):
    errors = []
    for url in urls:
        for attempt in range(2):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "ResearchBlogFigureCrop/1.0"})
                with urllib.request.urlopen(req, timeout=45) as response:
                    data = response.read(30 * 1024 * 1024 + 1)
                if not data.startswith(b"%PDF-") or len(data) > 30 * 1024 * 1024:
                    raise ValueError("Response was not a supported PDF")
                return data
            except Exception as exc:
                errors.append(f"{url}: {exc}")
                if attempt == 0:
                    time.sleep(2)
    raise RuntimeError("Could not fetch source PDF: " + "; ".join(errors))

def render(slug, cfg, local):
    out = ROOT / "assets" / "images" / slug / "original"
    out.mkdir(parents=True, exist_ok=True)
    if not local and all((out / f"fig-{n}.png").is_file() and (out / f"fig-{n}.png").stat().st_size > 1024 for n in cfg["figures"]):
        print(f"{slug}: using cached original figure crops")
        return
    data = Path(local).read_bytes() if local else fetch_pdf(cfg["urls"])
    with fitz.open(stream=data, filetype="pdf") as doc:
        if len(doc) != cfg["pages"] or cfg["title"].lower() not in doc[0].get_text().lower():
            raise ValueError(f"{slug}: unexpected source PDF or version")
        with tempfile.TemporaryDirectory() as tmp:
            for number, (page_number, coords) in cfg["figures"].items():
                page = doc[page_number - 1]
                if not re.search(r"Figure\s+" + str(number) + r"[:.]", page.get_text()):
                    raise ValueError(f"{slug}: expected Figure {number} not found on page {page_number}")
                r = page.rect
                if abs(r.width - 612) > 2 or abs(r.height - 792) > 2:
                    raise ValueError(f"{slug}: unexpected page geometry")
                clip = fitz.Rect(coords)
                pix = page.get_pixmap(matrix=fitz.Matrix(3, 3), clip=clip, alpha=False)
                pix.save(str(Path(tmp) / f"fig-{number}.png"))
            for number in cfg["figures"]:
                (out / f"fig-{number}.png").write_bytes((Path(tmp) / f"fig-{number}.png").read_bytes())
                print(f"{slug}: cropped original Figure {number}")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--picachu-pdf")
    parser.add_argument("--mx-like-pdf")
    args = parser.parse_args()
    for slug, cfg in PAPERS.items():
        render(slug, cfg, getattr(args, slug.replace("-", "_") + "_pdf"))

if __name__ == "__main__":
    main()
