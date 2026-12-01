"""Convert docs/paper/main.tex (our own, simple LaTeX) to an IEEE-style Word file.

    python docs/paper/tex_to_docx.py      (needs python-docx)
Output: docs/paper/SovereignStripe-IEEE-paper.docx
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

HERE = Path(__file__).resolve().parent
TEX = (HERE / "main.tex").read_text(encoding="utf-8")
FONT = "Times New Roman"
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]

macros = dict(re.findall(r"\\newcommand\{\\(\w+)\}\{([^}]*)\}", TEX))
cites = re.findall(r"\\bibitem\{([^}]+)\}", TEX)
cite_no = {k: i + 1 for i, k in enumerate(cites)}
labels: dict[str, str] = {}


def clean(s: str) -> str:
    """LaTeX inline -> plain text with **bold** / *italic* markers."""
    s = re.sub(r"\\(RES\w+)\{\}|\\(RES\w+)", lambda m: macros[m.group(1) or m.group(2)], s)
    s = re.sub(r"~?\\cite\{([^}]+)\}", lambda m: " [" + ", ".join(str(cite_no[c.strip()]) for c in m.group(1).split(",")) + "]", s)
    s = re.sub(r"Fig\.~\\ref\{([^}]+)\}", lambda m: "Fig. " + labels.get(m.group(1), "?"), s)
    s = re.sub(r"\\textbf\{([^}]*)\}", r"**\1**", s)
    s = re.sub(r"\\(?:emph|textit)\{([^}]*)\}", r"*\1*", s)
    s = re.sub(r"\\texttt\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\$([^$]*)\$", lambda m: m.group(1).replace("\\times", "×").replace("\\|", "‖").replace("\\,", "")
               .replace("\\textit{", "").replace("}", "").replace("{", "").replace("\\_", "_"), s)
    for a, b in (("\\,", " "), ("~", " "), ("---", "—"), ("--", "–"), ("``", "“"), ("''", "”"), ("\\%", "%"),
                 ("\\&", "&"), ("\\_", "_"), ("\\'e", "é"), ("\\'a", "á"), ("\\ ", " "), ("\\\\", " ")):
        s = s.replace(a, b)
    s = s.replace("Dr.\\", "Dr.")
    return re.sub(r"\s+", " ", s).strip()


def add_runs(p, text: str, size: float = 10, base_italic: bool = False) -> None:  # type: ignore[no-untyped-def]
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text):
        if not part:
            continue
        bold, italic = part.startswith("**"), part.startswith("*") and not part.startswith("**")
        r = p.add_run(part.strip("*") if (bold or italic) else part)
        r.bold, r.italic = bold or None, (italic or base_italic) or None
        r.font.size, r.font.name = Pt(size), FONT


def para(doc, text: str, size: float = 10, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent=True, italic=False,
         before=0, after=2):  # type: ignore[no-untyped-def]
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.first_line_indent = Inches(0.14) if indent else None
    pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), 1.0
    add_runs(p, text, size, italic)
    return p


def columns(section, n: int) -> None:  # type: ignore[no-untyped-def]
    cols = section._sectPr.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        section._sectPr.append(cols)
    cols.set(qn("w:num"), str(n))
    cols.set(qn("w:space"), "360")


def main() -> None:
    body = TEX.split("\\begin{document}", 1)[1].split("\\end{document}", 1)[0]
    # number figures in order of appearance
    for i, lab in enumerate(re.findall(r"\\label\{(fig:[^}]+)\}", body), 1):
        labels[lab] = str(i)

    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = FONT, Pt(10)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.left_margin = sec.right_margin = Inches(0.625)
    sec.top_margin, sec.bottom_margin = Inches(0.75), Inches(1.0)

    title = clean(re.search(r"\\title\{(.*?)\}\s*\n", body, re.S).group(1))
    para(doc, title, 22, WD_ALIGN_PARAGRAPH.CENTER, indent=False, after=10)
    authors = re.findall(r"\\IEEEauthorblockN\{([^}]*)\}\s*\\IEEEauthorblockA\{(.*?)\}\s*(?:\\and|\})", body, re.S)
    tbl = doc.add_table(rows=1, cols=len(authors))
    for cell, (name, aff) in zip(tbl.rows[0].cells, authors):
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_runs(p, clean(name), 10)
        for line in aff.split("\\\\"):
            q = cell.add_paragraph()
            q.alignment = WD_ALIGN_PARAGRAPH.CENTER
            q.paragraph_format.space_after = Pt(0)
            add_runs(q, "*" + clean(line) + "*" if "@" not in line else clean(line), 8.5)

    two = doc.add_section(WD_SECTION.CONTINUOUS)
    columns(two, 2)

    abstract = clean(re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", body, re.S).group(1))
    p = para(doc, "", 9, indent=False, before=12)
    r = p.add_run("Abstract—")
    r.bold = r.italic = True
    r.font.size, r.font.name = Pt(9), FONT
    add_runs(p, "**" + abstract + "**", 9)
    kw = clean(re.search(r"\\begin\{IEEEkeywords\}(.*?)\\end\{IEEEkeywords\}", body, re.S).group(1))
    p = para(doc, "", 9, indent=False, after=8)
    r = p.add_run("Index Terms—")
    r.bold = r.italic = True
    r.font.size, r.font.name = Pt(9), FONT
    add_runs(p, "**" + kw + "**", 9)

    main_text = body.split("\\end{IEEEkeywords}", 1)[1].split("\\begin{thebibliography}", 1)[0]
    sec_no, sub_no = 0, 0
    tokens = re.split(r"(\\section\*?\{[^}]*\}|\\subsection\{[^}]*\}|\\begin\{figure\*?\}.*?\\end\{figure\*?\}|"
                      r"\\begin\{itemize\}.*?\\end\{itemize\})", main_text, flags=re.S)
    for tok in tokens:
        if not tok.strip():
            continue
        if tok.startswith("\\section"):
            name = re.search(r"\{(.*)\}", tok).group(1)
            starred = tok.startswith("\\section*")
            if not starred:
                sec_no, sub_no = sec_no + 1, 0
            head = (name if starred else f"{ROMAN[sec_no - 1]}. {name}").upper()
            para(doc, clean(head), 10, WD_ALIGN_PARAGRAPH.CENTER, indent=False, before=8, after=4).paragraph_format.keep_with_next = True
        elif tok.startswith("\\subsection"):
            sub_no += 1
            name = re.search(r"\{(.*)\}", tok).group(1)
            p = para(doc, f"*{chr(64 + sub_no)}. {clean(name)}*", 10, WD_ALIGN_PARAGRAPH.LEFT, indent=False, before=6, after=2)
            p.paragraph_format.keep_with_next = True
        elif tok.startswith("\\begin{figure"):
            img = re.search(r"\\includegraphics\[[^]]*\]\{([^}]+)\}", tok).group(1)
            cap = clean(re.search(r"\\caption\{(.*?)\}\s*\\label", tok, re.S).group(1))
            lab = re.search(r"\\label\{([^}]+)\}", tok).group(1)
            wide = tok.startswith("\\begin{figure*}")
            if wide:  # span both columns, like LaTeX figure*
                columns(doc.add_section(WD_SECTION.CONTINUOUS), 1)
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next = True
            p.add_run().add_picture(str(HERE / "figures" / img), width=Inches(7.0 if wide else 3.4))
            para(doc, f"Fig. {labels[lab]}. {cap}", 8, WD_ALIGN_PARAGRAPH.JUSTIFY, indent=False, after=6)
            if wide:
                columns(doc.add_section(WD_SECTION.CONTINUOUS), 2)
        elif tok.startswith("\\begin{itemize}"):
            for item in re.split(r"\\item\s*", tok.split("\\begin{itemize}", 1)[1].split("\\end{itemize}")[0])[1:]:
                p = para(doc, "• " + clean(item), 10, indent=False, after=2)
                p.paragraph_format.left_indent = Inches(0.15)
                p.paragraph_format.first_line_indent = Inches(-0.12)
        else:
            for chunk in re.split(r"\n\s*\n", tok):
                text = clean(chunk)
                if text and not text.startswith("\\"):
                    para(doc, text)

    para(doc, "REFERENCES", 10, WD_ALIGN_PARAGRAPH.CENTER, indent=False, before=8, after=4)
    bib = TEX.split("\\begin{thebibliography}{99}", 1)[1].split("\\end{thebibliography}", 1)[0]
    for i, entry in enumerate(re.split(r"\\bibitem\{[^}]+\}", bib)[1:], 1):
        p = para(doc, f"[{i}] " + clean(entry), 8, WD_ALIGN_PARAGRAPH.JUSTIFY, indent=False, after=1)
        p.paragraph_format.left_indent = Inches(0.25)
        p.paragraph_format.first_line_indent = Inches(-0.25)

    out = HERE / "SovereignStripe-IEEE-paper.docx"
    doc.save(str(out))
    print("saved", out)


if __name__ == "__main__":
    main()
