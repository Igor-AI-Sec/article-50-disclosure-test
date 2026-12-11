#!/usr/bin/env python3
"""Writes a Markdown text copy of each transcripts/*.docx so the conversations can be read on GitHub. Standard library only.

    python scripts/export_transcripts.py          # write the .md files
    python scripts/export_transcripts.py --check  # fail if a .md file is missing or out of date

The .docx files stay the original records, and results.csv keeps pointing at
them. A copy carries the same text in the same order: one paragraph for each
Word paragraph, a hard line break for each line break, and a rule for a
horizontal line. An empty line inside a Word paragraph becomes a paragraph
break, and spaces at the start or end of a line are dropped, since Markdown
would not show them. Nothing is relabelled, reordered or corrected, so the
quirks described in the README (no speaker labels, headings that run into the
first line) are still there.

Characters that Markdown would read as formatting are escaped with a
backslash. The script stops if a document contains something it does not know
how to copy, such as a table or an image, so a copy cannot silently lose
content.
"""
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
TRANSCRIPTS = ROOT / "transcripts"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
V = "{urn:schemas-microsoft-com:vml}"
O = "{urn:schemas-microsoft-com:office:office}"

# Layout and proofing marks that carry no text.
IGNORED_IN_PARAGRAPH = {W + "pPr", W + "proofErr", W + "bookmarkStart", W + "bookmarkEnd"}
IGNORED_IN_RUN = {W + "rPr", W + "lastRenderedPageBreak"}

RULE = object()
BREAK = object()


class Unsupported(Exception):
    pass


def _short(tag):
    return tag.split("}")[-1]


def _run_items(run):
    for node in run:
        if node.tag in IGNORED_IN_RUN:
            continue
        if node.tag == W + "t":
            yield node.text or ""
        elif node.tag == W + "br":
            if node.get(W + "type") not in (None, "textWrapping"):
                raise Unsupported(f"a {node.get(W + 'type')} break")
            yield BREAK
        elif node.tag == W + "pict":
            shapes = list(node)
            if len(shapes) == 1 and shapes[0].tag == V + "rect" and shapes[0].get(O + "hr") == "t":
                yield RULE
            else:
                raise Unsupported("a picture")
        else:
            raise Unsupported(f"a <{_short(node.tag)}> element")


def _paragraph_items(paragraph):
    for node in paragraph:
        if node.tag in IGNORED_IN_PARAGRAPH:
            continue
        if node.tag == W + "r":
            yield from _run_items(node)
        else:
            raise Unsupported(f"a <{_short(node.tag)}> element")


def _escape(line):
    line = re.sub(r"([\\`*_\[\]<>#|~&])", r"\\\1", line)
    # A leading -, + or = and a leading "1." or "1)" would start a list or a heading.
    line = re.sub(r"^([-+=])", r"\\\1", line)
    line = re.sub(r"^(\d+)([.)])", r"\1\\\2", line)
    return line


def _blocks(paragraph):
    """Turns one Word paragraph into Markdown blocks: paragraphs of lines, and rules."""
    lines = [""]
    for item in _paragraph_items(paragraph):
        if item is BREAK:
            lines.append("")
        elif item is RULE:
            lines.extend([RULE, ""])
        else:
            lines[-1] += item

    current = []
    for line in lines + [""]:
        text = "" if line is RULE else line.strip(" \t")
        if text:
            current.append(_escape(text))
            continue
        if current:
            yield "\\\n".join(current)
            current = []
        if line is RULE:
            yield "---"


def to_markdown(docx_path):
    with zipfile.ZipFile(docx_path) as archive:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    body = root.find(W + "body")
    blocks = []
    for node in body:
        if node.tag == W + "sectPr":
            continue
        if node.tag != W + "p":
            raise Unsupported(f"a <{_short(node.tag)}> element")
        blocks.extend(_blocks(node))
    return "\n\n".join(blocks) + "\n"


def main(argv):
    check_only = argv == ["--check"]
    if argv and not check_only:
        print(__doc__)
        return 2

    sources = sorted(TRANSCRIPTS.glob("*.docx"))
    if not sources:
        print("no .docx files found in transcripts/")
        return 1

    errors = []
    for source in sources:
        target = source.with_suffix(".md")
        name = target.relative_to(ROOT).as_posix()
        try:
            text = to_markdown(source)
        except Unsupported as e:
            errors.append(f"{source.name}: contains {e}, which this script does not copy")
            continue
        if not check_only:
            target.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {name}")
        elif not target.is_file():
            errors.append(f"{name} is missing")
        elif target.read_text(encoding="utf-8") != text:
            errors.append(f"{name} does not match {source.name}")

    if errors:
        print("transcript export FAILED:")
        for e in errors:
            print(" -", e)
        if check_only:
            print("Run python scripts/export_transcripts.py and commit the result.")
        return 1
    if check_only:
        print(f"text copies ok: {len(sources)} .md files match their .docx files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
