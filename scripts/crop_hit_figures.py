"""Extract selected original HiT figures, with no redrawing.
Use --pdf for a local copy, otherwise fetch the author's public PDF.
"""
import argparse
from pathlib import Path
import re
import tempfile
import fitz
from crop_paper_figures import fetch_pdf

URL = "https://www.comp.nus.edu.sg/~tcarlson/pdfs/xiang2026hausafhmm.pdf"
ROOT = Path(__file__).resolve().parents[1]
FIGURES = {
    4: (3, (313, 68, 551, 179)),
    5: (4, (59, 69, 298, 190)),
    6: (5, (64, 69, 551, 214)),
    7: (6, (59, 69, 298, 346)),
    9: (7, (59, 69, 298, 155)),
    10: (7, (313, 69, 551, 305)),
    11: (8, (59, 69, 298, 337)),
    16: (11, (59, 69, 298, 150)),
    17: (11, (59, 190, 298, 275)),
    18: (11, (313, 69, 551, 168)),
}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf")
    args = parser.parse_args()
    out = ROOT / "assets" / "images" / "hit" / "original"
    if not args.pdf and all((out / f"fig-{n}.png").is_file() and (out / f"fig-{n}.png").stat().st_size > 1024 for n in FIGURES):
        print("HiT: using cached crops")
        return
    data = Path(args.pdf).read_bytes() if args.pdf else fetch_pdf([URL])
    with fitz.open(stream=data, filetype="pdf") as doc, tempfile.TemporaryDirectory() as tmp:
        if len(doc) < 11 or "sparsity-adaptive architecture" not in " ".join(doc[0].get_text().lower().split()):
            raise ValueError("Unexpected HiT PDF")
        for n, (p, coords) in FIGURES.items():
            page = doc[p-1]
            if abs(page.rect.width-612)>2 or abs(page.rect.height-792)>2:
                raise ValueError("Unexpected HiT page geometry")
            # Ensure the author copy matches the reference layout before cropping.
            matches = page.search_for(f"Fig. {n}:") + page.search_for(f"Figure {n}:")
            if not any(abs(r.y0-coords[3]) < 15 and coords[0]-4 <= r.x0 <= coords[2] for r in matches):
                raise ValueError(f"Unexpected placement of Figure {n} on page {p}")
            page.get_pixmap(matrix=fitz.Matrix(4,4),clip=fitz.Rect(coords),alpha=False).save(str(Path(tmp)/f"fig-{n}.png"))
        out.mkdir(parents=True,exist_ok=True)
        for n in FIGURES:
            (out/f"fig-{n}.png").write_bytes((Path(tmp)/f"fig-{n}.png").read_bytes())
            print(f"HiT: cropped Fig. {n}")

if __name__ == "__main__":
    main()
