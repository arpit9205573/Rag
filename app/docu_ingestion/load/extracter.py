#!/usr/bin/env python3
"""Extract text, tables, images and graphs from a PDF.

Install:  pip install pymupdf
Run:      python pdf_extractor.py input.pdf -o output
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import pymupdf

DPI = 200


def save_region(page, rect, path):
    page.get_pixmap(clip=rect, dpi=DPI).save(path)


def cell_lines(page, rect):
    """Return [(y, text)] for one table cell, marking superscripts ^ and subscripts _."""
    if rect is None:
        return []
    spans = [s for b in page.get_text("dict", clip=rect)["blocks"] if b["type"] == 0
             for line in b["lines"] for s in line["spans"] if s["text"].strip()]
    if not spans:
        return []
    big = max(s["size"] for s in spans)
    lines = []
    for s in sorted(spans, key=lambda s: (s["size"] < big * 0.85, s["origin"][1])):
        base = s["origin"][1]
        small = s["size"] < big * 0.85
        near = min(lines, key=lambda l: abs(l["y"] - base), default=None)
        if near and abs(near["y"] - base) < big * (0.7 if small else 0.35):
            mark = ""
            if small:
                mark = "^" if base < near["y"] - 1 else "_" if base > near["y"] + 1 else ""
            near["spans"].append((s, mark))
        else:
            lines.append({"y": base, "spans": [(s, "")]})
    result = []
    for line in sorted(lines, key=lambda l: l["y"]):
        text, end, last = "", None, ""
        for s, mark in sorted(line["spans"], key=lambda x: x[0]["bbox"][0]):
            if end is not None and s["bbox"][0] - end > big * 0.15:
                text += " "
            text += (mark if mark != last else "") + s["text"].strip()
            end, last = s["bbox"][2], mark
        result.append((line["y"], text))
    return result


def split_rows(page, table):
    """Rebuild rows, splitting those where several rows were merged into one."""
    rows = []
    for index, row in enumerate(table.rows):
        cells = [cell_lines(page, pymupdf.Rect(c) if c else None) for c in row.cells]
        multi = [c for c in cells if len(c) > 1]
        if index == 0 or len(multi) < 2:  # header, or an ordinary row
            rows.append([" ".join(t for _, t in c) for c in cells])
            continue
        anchors = [y for y, _ in max(multi, key=len)]
        new = [[[] for _ in cells] for _ in anchors]
        for col, lines in enumerate(cells):
            for y, text in lines:
                nearest = min(range(len(anchors)), key=lambda i: abs(anchors[i] - y))
                new[nearest][col].append(text)
        rows += [[" ".join(c) for c in r] for r in new]
    return rows


def get_tables(page, number, out):
    tables = []
    for found in page.find_tables().tables:
        rows = split_rows(page, found)
        cells = [c for row in rows for c in row]
        # Chart gridlines can look like a table: require 2x2 and mostly filled cells
        if len(rows) < 2 or len(rows[0]) < 2 or sum(map(bool, cells)) < len(cells) * 0.4:
            continue
        name = f"tables/page{number}_table{len(tables) + 1}.csv"
        with open(out / name, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows(rows)
        tables.append({"file": name, "bbox": list(pymupdf.Rect(found.bbox)), "rows": rows})
    return tables


def get_images(page, number, out):
    images = []
    for info in page.get_image_info():
        rect = pymupdf.Rect(info["bbox"]) & page.rect
        if rect.is_empty or rect.width < 20 or rect.height < 20:
            continue
        name = f"images/page{number}_image{len(images) + 1}.png"
        save_region(page, rect, out / name)
        images.append({"file": name, "bbox": list(rect)})
    return images


def get_graphs(page, number, out, skip):
    """Find charts and diagrams drawn as vector shapes, and save them as PNG."""
    graphs = []
    drawings = page.get_drawings()
    for rect in page.cluster_drawings(drawings=drawings):
        shapes = sum(rect.contains(d["rect"]) for d in drawings)
        if rect.width < 80 or rect.height < 60 or shapes < 4:
            continue
        if any(rect.intersects(pymupdf.Rect(s["bbox"])) for s in skip):
            continue
        area = (rect + (-35, -25, 15, 30)) & page.rect  # room for axis labels
        name = f"graphs/page{number}_graph{len(graphs) + 1}.png"
        save_region(page, area, out / name)
        labels = page.get_text("text", clip=area).split("\n")
        graphs.append({"file": name, "bbox": list(area), "labels": [t for t in labels if t.strip()]})
    return graphs


def get_text(page, skip):
    """Return text blocks that are not already part of a table or graph."""
    blocks = []
    for block in page.get_text("dict", sort=True)["blocks"]:
        if block["type"] != 0:
            continue
        rect = pymupdf.Rect(block["bbox"])
        center = (rect.tl + rect.br) / 2
        if any(center in pymupdf.Rect(s["bbox"]) for s in skip):
            continue
        spans = [s for line in block["lines"] for s in line["spans"]]
        text = " ".join("".join(s["text"] for s in line["spans"]).strip() for line in block["lines"]).strip()
        if text:
            blocks.append({"text": text, "bbox": list(rect), "font_size": round(max(s["size"] for s in spans), 1)})
    return blocks


def extract(pdf_path, out_dir, password=None):
    out = Path(out_dir)
    for folder in ("images", "tables", "graphs"):
        (out / folder).mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(pdf_path)
    if doc.needs_pass and not doc.authenticate(password or ""):
        sys.exit("This PDF needs a password. Use --password.") 

    result = {"file": Path(pdf_path).name, "page_count": doc.page_count, "pages": []}
    plain = []
    for number, page in enumerate(doc, start=1):
        tables = get_tables(page, number, out)
        images = get_images(page, number, out)
        graphs = get_graphs(page, number, out, tables + images)
        texts = get_text(page, tables + graphs)
        result["pages"].append({"page": number, "text": texts, "tables": tables,
                                "images": images, "graphs": graphs})

        # Plain text in top-to-bottom order, with placeholders for non-text items
        items = [(t["bbox"][1], t["text"]) for t in texts]
        items += [(t["bbox"][1], "\n".join(" | ".join(r) for r in t["rows"])) for t in tables]
        items += [(i["bbox"][1], f"[Image: {i['file']}]") for i in images]
        items += [(g["bbox"][1], f"[Graph: {g['file']}]") for g in graphs]
        plain.append(f"--- Page {number} ---\n" + "\n\n".join(s for _, s in sorted(items, key=lambda x: x[0])))
        if not texts and not tables and images:
            print(f"Page {number}: no selectable text. It may be scanned and need OCR.")

    (out / "text.txt").write_text("\n\n".join(plain), encoding="utf-8")
    (out / "data.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    for key in ("tables", "images", "graphs"):
        print(f"{key}: {sum(len(p[key]) for p in result['pages'])}")
    print(f"Saved to {out.resolve()}")
    return result


# if __name__ == "__main__":
#     parser = argparse.ArgumentParser(description=__doc__)
#     parser.add_argument("pdf")
#     parser.add_argument("-o", "--output", default="output")
#     parser.add_argument("--password")
#     args = parser.parse_args()
#     extract(args.pdf, args.output, args.password)