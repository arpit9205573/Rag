import csv
import io
import re
from pathlib import Path

import pdfplumber
from docx import Document as WordDocument
from openpyxl import load_workbook
from pptx import Presentation

from app.core.config import CHUNK_CHARACTERS, CHUNK_OVERLAP


def _chunks(text: str):
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_CHARACTERS, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start, end)
            if boundary > start + CHUNK_CHARACTERS // 2:
                end = boundary
        fragment = text[start:end].strip()
        if fragment:
            chunks.append(fragment)
        if end == len(text):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    return chunks


def _load_pdf(path: Path):
    records = []
    with pdfplumber.open(path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            for chunk in _chunks(text):
                records.append((f"Page {page_number}", chunk))
            for table_number, rows in enumerate(page.extract_tables() or [], start=1):
                rendered = "\n".join(
                    " | ".join("" if value is None else str(value) for value in row)
                    for row in rows
                )
                for chunk in _chunks(rendered):
                    records.append((f"Page {page_number}, Table {table_number}", chunk))
    return records


def _load_docx(path: Path):
    doc = WordDocument(path)
    texts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table_number, table in enumerate(doc.tables, start=1):
        texts.append(
            f"Table {table_number}: " + " | ".join(
                " / ".join(cell.text.strip() for cell in row.cells) for row in table.rows
            )
        )
    return [(f"Paragraph {number}", chunk)
            for number, chunk in enumerate(_chunks("\n".join(texts)), start=1)]


def _load_pptx(path: Path):
    records = []
    presentation = Presentation(path)
    for number, slide in enumerate(presentation.slides, start=1):
        parts = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text.strip():
                parts.append(shape.text.strip())
            if getattr(shape, "has_table", False):
                parts.extend(
                    " | ".join(cell.text.strip() for cell in row.cells)
                    for row in shape.table.rows
                )
        for chunk in _chunks("\n".join(parts)):
            records.append((f"Slide {number}", chunk))
    return records


def _load_xlsx(path: Path):
    records = []
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            rows = [
                " | ".join("" if value is None else str(value) for value in row)
                for row in sheet.iter_rows(values_only=True)
            ]
            for number, chunk in enumerate(_chunks("\n".join(rows)), start=1):
                records.append((f"Sheet {sheet.title}, section {number}", chunk))
    finally:
        workbook.close()
    return records


def _load_csv(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    rows = csv.reader(io.StringIO(text))
    rendered = "\n".join(" | ".join(row) for row in rows)
    return [(f"Section {number}", chunk)
            for number, chunk in enumerate(_chunks(rendered), start=1)]


def extract_chunks(path: Path):
    extension = path.suffix.lower()
    if extension == ".pdf":
        records = _load_pdf(path)
    elif extension == ".docx":
        records = _load_docx(path)
    elif extension == ".pptx":
        records = _load_pptx(path)
    elif extension == ".xlsx":
        records = _load_xlsx(path)
    elif extension == ".csv":
        records = _load_csv(path)
    elif extension in {".txt", ".md"}:
        content = path.read_text(encoding="utf-8-sig")
        records = [(f"Section {number}", chunk)
                   for number, chunk in enumerate(_chunks(content), start=1)]
    else:
        raise ValueError(f"Unsupported file format: {extension}")

    if not records:
        raise ValueError(
            "No extractable text found. Scanned PDFs require OCR before upload."
        )
    return records
