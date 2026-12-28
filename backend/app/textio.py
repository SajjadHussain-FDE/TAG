"""Reading text out of uploaded documents, and checking that what an AI quotes is really in that text."""
import io
import re
import unicodedata


def pdf_pages(data: bytes, max_pages: int) -> list[str]:
    from pypdf import PdfReader
    pages = PdfReader(io.BytesIO(data)).pages
    if len(pages) > max_pages:
        raise ValueError(f"The PDF has more than {max_pages} pages.")
    return [p.extract_text() or "" for p in pages]


def docx_text(data: bytes) -> str:
    """Headers and text boxes too: resumes often keep the name and contact details there."""
    import docx
    from docx.oxml.ns import qn
    from docx.table import Table

    def blocks(holder) -> list[str]:
        out = []
        for block in holder.iter_inner_content():
            if isinstance(block, Table):
                for row in block.rows:  # merged cells repeat, so drop repeats within a row
                    out.append(" | ".join(dict.fromkeys(c.text for c in row.cells)))
            else:
                out.append(block.text)
        return out

    def boxes(element) -> list[str]:
        return ["".join(t.text or "" for t in p.iter(qn("w:t")))
                for box in element.iter(qn("w:txbxContent")) for p in box.iter(qn("w:p"))]

    doc = docx.Document(io.BytesIO(data))
    heads, seen = [], set()
    for s in doc.sections:
        for header in (s.first_page_header, s.header, s.footer):
            if not header.is_linked_to_previous:
                heads += blocks(header) + boxes(header._element)
    # Word stores a text box twice (modern and fallback drawing), so keep each box line once.
    extra = [line for line in heads + boxes(doc.element.body) if line.strip() and not (line in seen or seen.add(line))]
    return "\n".join(extra + blocks(doc))


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).translate(str.maketrans("‘’“”–—", "''\"\"--"))
    return " ".join(s.casefold().split())


def has(term: str, text: str) -> bool:
    """Whole-word match: "Java" is not in "JavaScript", "C" is not in "C++". Both arguments already normalised."""
    return bool(term) and re.search(rf"(?<![a-z0-9]){re.escape(term)}s?(?![a-z0-9+#])", text) is not None


def backed(term: str, quote: str, doc: str) -> bool:
    """The quote is in the (normalised) document and the term ("A / B" = every part) is in the quote."""
    q = norm(quote)
    return bool(q) and q in doc and all(has(part, q) for part in norm(term).split(" / "))
