#!/usr/bin/env python3
"""Heading-based parent-child chunking for Markdown files.

Chunk:     python chunker.py final_document.md -o chunks.json
Folder:    python chunker.py docs/ -o chunks.json
Evaluate:  python chunker.py final_document.md --evaluate questions.json
           (needs: pip install langchain-cohere python-dotenv)
"""
import argparse
import json
import math
import re
from pathlib import Path

PARENT_TOKENS = 1500
CHILD_TOKENS = 300
OVERLAP_TOKENS = 40


def tokens(text):
    return len(text) // 4  # rough estimate, good enough for sizing


def parse_blocks(markdown):
    """Return (kind, text) blocks: heading, code, math, table, quote or text."""
    lines, blocks, i = markdown.splitlines(), [], 0
    while i < len(lines):
        line = lines[i].strip()
        start = i
        if not line:
            i += 1
            continue
        if line.startswith("```") or line.startswith("$$"):
            fence = line[:3] if line.startswith("```") else "$$"
            kind = "code" if fence == "```" else "math"
            closed = fence == "$$" and len(line) > 2 and line.endswith("$$")
            i += 1
            while not closed and i < len(lines):
                closed = lines[i].strip().endswith(fence)
                i += 1
        elif re.match(r"#{1,6}\s", line):
            kind, i = "heading", i + 1
        elif line[0] in "|>":
            kind = "table" if line[0] == "|" else "quote"
            while i < len(lines) and lines[i].strip().startswith(line[0]):
                i += 1
        else:
            kind, i = "text", i + 1
            while i < len(lines) and lines[i].strip() and not re.match(r"\s*(#{1,6}\s|\||>|```|\$\$)", lines[i]):
                i += 1
        blocks.append((kind, "\n".join(lines[start:i]).strip()))
    return attach_captions(blocks)


def attach_captions(blocks):
    """Keep 'Table 1:' and 'Figure 1:' captions with their table or figure."""
    result = []
    caption = re.compile(r"(Table|Figure|Fig\.)\s*\d+\s*[:.]")
    for kind, text in blocks:
        if result:
            previous_kind, previous = result[-1]
            before = previous_kind == "text" and caption.match(previous) and kind in ("table", "quote")
            after = kind == "text" and caption.match(text) and previous_kind in ("table", "quote")
            if before or after:
                atomic = kind if before else previous_kind
                result[-1] = (atomic, previous + "\n\n" + text)
                continue
        result.append((kind, text))
    return result


def sections(blocks):
    """Group blocks under their heading path. No headings gives one section."""
    path, body, result = [], [], []
    for kind, text in blocks:
        if kind == "heading":
            if body:
                result.append(([title for _, title in path], body))
                body = []
            level = len(text) - len(text.lstrip("#"))
            path = [p for p in path if p[0] < level] + [(level, text[level:].strip())]
        else:
            body.append((kind, text))
    if body:
        result.append(([title for _, title in path], body))
    return result


def split_text(text, limit, overlap):
    """Split long text at sentence ends, or at words if a sentence is too long."""
    units = []
    for sentence in re.split(r"(?<=[.!?।])\s+", text):
        units += sentence.split() if tokens(sentence) > limit else [sentence]
    pieces, current = [], []
    for unit in units:
        if current and tokens(" ".join(current + [unit])) > limit:
            pieces.append(" ".join(current))
            tail = []
            for old in reversed(current):
                if tokens(" ".join([old] + tail)) > overlap:
                    break
                tail.insert(0, old)
            current = tail
        current.append(unit)
    if current:
        pieces.append(" ".join(current))
    return pieces


def split_table(text, limit):
    """Split a large table between rows and repeat its header."""
    lines = text.splitlines()
    rows = [i for i, line in enumerate(lines) if line.strip().startswith("|")]
    if len(rows) < 4:
        return [text]
    before, after = lines[:rows[0]], lines[rows[-1] + 1:]
    header, body = lines[rows[0]:rows[0] + 2], lines[rows[0] + 2:rows[-1] + 1]
    pieces, current = [], []
    for row in body:
        if current and tokens("\n".join(before + header + current + [row] + after)) > limit:
            pieces.append(current)
            current = []
        current.append(row)
    pieces.append(current)
    return ["\n".join(before + header + p + after).strip() for p in pieces]


def pack(blocks, limit, overlap=0):
    """Join blocks into chunks up to the limit, without cutting atomic blocks."""
    pieces = []
    for kind, text in blocks:
        if tokens(text) <= limit:
            pieces.append((kind, text))
        elif kind == "text":
            pieces += [(kind, p) for p in split_text(text, limit, overlap)]
        elif kind == "table":
            pieces += [(kind, p) for p in split_table(text, limit)]
        else:
            pieces.append((kind, text))  # figures, code and equations stay whole
    chunks, current = [], []
    for piece in pieces:
        if current and tokens("\n\n".join(t for _, t in current + [piece])) > limit:
            chunks.append(current)
            current = []
        current.append(piece)
    if current:
        chunks.append(current)
    return chunks


def chunk_file(path):
    parents, children = [], []
    for heading, body in sections(parse_blocks(path.read_text(encoding="utf-8"))):
        heading_path = " > ".join(heading)
        for parent_blocks in pack(body, PARENT_TOKENS):
            parent_id = f"{path.stem}-p{len(parents)}"
            parents.append({"id": parent_id, "source": path.name, "heading": heading_path,
                            "text": "\n\n".join(t for _, t in parent_blocks)})
            # Tables and figures get their own child; other blocks are packed together
            groups, run = [], []
            for block in parent_blocks:
                if block[0] in ("table", "quote"):
                    groups += pack(run, CHILD_TOKENS, OVERLAP_TOKENS) + pack([block], CHILD_TOKENS)
                    run = []
                else:
                    run.append(block)
            groups += pack(run, CHILD_TOKENS, OVERLAP_TOKENS)
            for group in groups:
                kinds = {kind for kind, _ in group}
                text = "\n\n".join(t for _, t in group)
                children.append({
                    "id": f"{path.stem}-c{len(children)}", "parent_id": parent_id,
                    "source": path.name, "heading": heading_path,
                    "type": "table" if "table" in kinds else "figure" if "quote" in kinds else "text",
                    "text": f"{heading_path}\n\n{text}" if heading_path else text,
                })
    return parents, children


def evaluate(parents, children, questions_file, top_k=5):
    """Check whether the passage holding each answer is in the top_k parents."""
    from dotenv import load_dotenv
    from langchain_cohere import CohereEmbeddings

    load_dotenv()
    model = CohereEmbeddings(model="embed-v4.0")
    questions = json.loads(Path(questions_file).read_text(encoding="utf-8"))
    vectors = model.embed_documents([c["text"] for c in children])
    text_of = {p["id"]: p["text"] for p in parents}

    def normal(text):
        return " ".join(re.sub(r"[*_`]", "", text).lower().split())

    def cosine(a, b):
        return sum(x * y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b) or 1)

    hits, reciprocal = 0, 0.0
    for item in questions:
        query = model.embed_query(item["question"])
        order = sorted(range(len(children)), key=lambda i: cosine(query, vectors[i]), reverse=True)
        found = list(dict.fromkeys(children[i]["parent_id"] for i in order))[:top_k]
        rank = next((n for n, pid in enumerate(found, 1)
                     if normal(item["answer"]) in normal(text_of[pid])), None)
        if rank:
            hits, reciprocal = hits + 1, reciprocal + 1 / rank
        else:
            print("MISSED:", item["question"])
    print(f"Recall@{top_k}: {hits / len(questions):.2f}   MRR: {reciprocal / len(questions):.2f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="a .md file or a folder of .md files")
    parser.add_argument("-o", "--output", default="chunks.json")
    parser.add_argument("--evaluate", metavar="QUESTIONS_JSON")
    args = parser.parse_args()

    source = Path(args.input)
    files = sorted(source.glob("*.md")) if source.is_dir() else [source]
    parents, children = [], []
    for path in files:
        p, c = chunk_file(path)
        parents, children = parents + p, children + c
        print(f"{path.name}: {len(p)} parents, {len(c)} children")
    if not children:
        parser.error("No Markdown content found")

    result = {"parents": parents, "children": children}
    Path(args.output).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {args.output}")
    if args.evaluate:
        evaluate(parents, children, args.evaluate)


# if __name__ == "__main__":
#     main()