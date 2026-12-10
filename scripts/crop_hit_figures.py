"""Extract selected original HiT figures, with no redrawing.
Use --pdf for a local copy, otherwise fetch the author's public PDF.
"""
import argparse
from pathlib import Path
import re
import fitz
from crop_paper_figures import fetch_pdf

URL = "https://www.comp.nus.edu.sg/~tcarlson/pdfs/xiang2026hausafhmm.pdf"
ROOT = Path(__file__).resolve().parents[1]
# Reference geometry measured from the supplied IEEE PDF, in points.
# Caption anchors allow the public author copy to have different vertical offsets.
# number: (reference page, crop rectangle, reference caption y)
FIGURES = {
    4: (3, (313, 68, 551, 179), 181.45),
    5: (4, (59, 69, 298, 190), 192.48),
    6: (5, (64, 69, 551, 214), 220.41),
    7: (6, (59, 69, 298, 346), 351.86),
    9: (7, (59, 69, 298, 155), 159.81),
    10: (7, (313, 69, 551, 305), 309.77),
    11: (8, (59, 69, 298, 337), 342.06),
    16: (11, (59, 69, 298, 150), 155.21),
    17: (11, (59, 190, 298, 275), 279.21),
    18: (11, (313, 69, 551, 168), 172.49),
}

def find_caption(doc, n, reference_page, coords, reference_y):
    # Captions can differ in spaces/punctuation and wrap across text spans.
    pattern = re.compile(r"^\s*(?:Fig\.?|Figure)\s*" + str(n) + r"\s*[:.]", re.I)
    candidates = []
    for i, page in enumerate(doc):
        if abs(i + 1 - reference_page) > 2:
            continue
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                value = "".join(span["text"] for span in line["spans"])
                if pattern.match(value):
                    r = fitz.Rect(line["bbox"])
                    if coords[0] - 20 <= r.x0 <= coords[2]:
                        score = 100 * abs(i+1-reference_page) + abs(r.y0-reference_y)
                        candidates.append((score, i, r))
        # Some PDFs split the figure label into individual text lines/spans.
        for label in (f"Fig. {n}:", f"Figure {n}:", f"Fig. {n}.", f"Fig.{n}:"):
            for r in page.search_for(label):
                if coords[0]-20 <= r.x0 <= coords[2]:
                    score = 100 * abs(i+1-reference_page) + abs(r.y0-reference_y)
                    candidates.append((score,i,r))
    if not candidates:
        raise ValueError(f"Cannot locate caption for Fig. {n}")
    _, i, caption = min(candidates, key=lambda x: x[0])
    return doc[i], caption


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf")
    args = parser.parse_args()
    out = ROOT / "assets" / "images" / "hit" / "original"
    if not args.pdf and all((out / f"fig-{n}.png").is_file() and (out / f"fig-{n}.png").stat().st_size > 1024 for n in FIGURES):
        print("HiT: using cached crops")
        return
    data = Path(args.pdf).read_bytes() if args.pdf else fetch_pdf([URL])
    out.mkdir(parents=True, exist_ok=True)
    failures = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        if len(doc) < 11 or "sparsity-adaptive architecture" not in " ".join(doc[0].get_text().lower().split()):
            raise ValueError("Unexpected HiT PDF")
        for n, (p, coords, anchor_y) in FIGURES.items():
            try:
                page, caption = find_caption(doc, n, p, coords, anchor_y)
                if abs(page.rect.width-612)>2 or abs(page.rect.height-792)>2:
                    raise ValueError(f"Unexpected page geometry: {page.rect}")
                dy = caption.y0 - anchor_y
                x0, y0, x1, y1 = coords
                # Top-of-page figures start at the normal content margin.
                # Keep a margin above the caption; avoid cropping the caption.
                top = y0 if y0 < 100 else y0 + dy
                bottom = y1 + dy
                if bottom <= top + 25 or bottom >= page.rect.height:
                    raise ValueError(f"Invalid crop: {top}, {bottom}")
                clip = fitz.Rect(x0, top, x1, bottom) & page.rect
                target = out / f"fig-{n}.png"
                tmp = out / f".fig-{n}.tmp.png"
                page.get_pixmap(matrix=fitz.Matrix(4,4), clip=clip, alpha=False).save(str(tmp))
                if tmp.stat().st_size < 1024:
                    raise ValueError("Empty figure")
                tmp.replace(target)
                print(f"HiT: cropped Fig. {n}, page {page.number+1}, caption={caption}, clip={clip}, bytes={target.stat().st_size}", flush=True)
            except Exception as exc:
                failures.append(n)
                print(f"HiT: Fig. {n} failed: {exc}", flush=True)
        if failures:
            raise RuntimeError(f"Missing HiT figures: {failures}")


if __name__ == "__main__":
    main()
