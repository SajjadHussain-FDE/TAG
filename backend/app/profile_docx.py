"""Writes a candidate profile into the company's Word template (logo and footer come from the template file)."""
import io
from copy import deepcopy
from pathlib import Path

from .profile import TITLES
from .resume_parse import JOB_DATES

TEMPLATE = Path(__file__).parent / "templates" / "profile.docx"


def build(name: str, blocks: list[dict]) -> bytes:
    import docx
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    doc = docx.Document(TEMPLATE)
    paras = doc.paragraphs
    title = paras[0]
    heading = next(p for p in paras if p.style.name == "Heading 1")
    bullet = next(p for p in paras if p.style.name == "List Bullet")
    summary = paras[paras.index(heading) + 1]
    job = next(p for p in paras if "[Job Title" in p.text)
    # the template's own paragraphs are copied: their spacing and bold/italic are set on them, not on the style
    protos = {k: deepcopy(p._p) for k, p in (("heading", heading), ("bullet", bullet), ("para", summary), ("job", job))}
    job_styles = [deepcopy(r._r.rPr) for r in job.runs]  # title, company and dates, city

    body = doc.element.body
    for child in list(body):
        if child is not title._p and child.tag != qn("w:sectPr"):
            body.remove(child)
    next(r for r in title.runs if "[" in r.text).text = name  # the other run holds the logo

    def add(kind: str, pieces: list[tuple], space_before: bool = True) -> None:
        p = deepcopy(protos[kind])
        for child in list(p):
            if child.tag != qn("w:pPr"):
                p.remove(child)
        body.insert(len(body) - 1, p)
        par = Paragraph(p, title._parent)
        if not space_before:
            par.paragraph_format.space_before = 0
        for text, style, bold in pieces:
            run = par.add_run(text)
            if style is not None:
                run._r.insert(0, deepcopy(style))
            if bold:
                run.bold = True

    section, previous = None, ""
    for b in blocks:
        head = TITLES[b["section"]] if TITLES[b["section"]] is not None else b["title"]
        if (b["section"], head) != section:
            section = (b["section"], head)
            if head:
                add("heading", [(head, None, False)])
        text = b["text"]
        if b["kind"] == "job":
            parts = text.split(" | ")
            place = parts.pop() if len(parts) > 2 and not JOB_DATES.search(parts[-1]) else ""
            pieces = [(parts[0], job_styles[0], False)]
            if parts[1:]:
                pieces.append((" | " + " | ".join(parts[1:]), job_styles[1], False))
            if place:
                pieces.append((" | " + place, job_styles[-1], False))
            add("job", pieces, space_before=previous != "job")
        elif b["kind"] == "sub":
            add("para", [(text, None, True)])
        else:
            add(b["kind"], [(text, None, False)])
        previous = b["kind"]

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
