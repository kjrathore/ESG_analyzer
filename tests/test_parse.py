import pymupdf
import pytest

from esg_analyzer.parse import pdf


def test_page_range():
    assert pdf.parse_page_range("", 5) == range(1, 6)
    assert pdf.parse_page_range("3-10", 5) == range(3, 6)  # clipped
    with pytest.raises(ValueError):
        pdf.parse_page_range("8-9", 5)


def test_boilerplate_detects_repeated_footer():
    def page(i):
        letter = chr(97 + i)
        top = [f"intro {letter}{k}" for k in "abcdef"]  # unique edge lines
        bottom = [f"outro {letter}{k}" for k in "abcde"]
        middle = [f"Scope 1 emissions were {i} Mt"]  # differs only by a digit, mid-page
        return [f"Report 2024 | Page {i}", *top, *middle, *bottom, "Footer"]

    pages = [page(i) for i in range(10)]
    boiler = pdf.find_boilerplate(pages)
    assert "Report 2024 | Page #" in boiler
    assert "Footer" in boiler
    assert not any(b.startswith("Scope") for b in boiler)


def test_continued_header_regex():
    assert pdf.CONTINUED_RE.match("Foreword continued")
    assert not pdf.CONTINUED_RE.match("Progress on emissions continued to improve in 2024")


def test_section_breadcrumbs_follow_outline():
    toc = [(1, "Overview", 1), (2, "Foreword", 3), (1, "Carbon", 10), (2, "Scope 3", 12)]
    idx = pdf.section_index(toc)
    assert pdf.section_for_page(idx, 4) == "Overview > Foreword"
    assert pdf.section_for_page(idx, 12) == "Carbon > Scope 3"


def test_chunks_respect_size_and_overlap():
    paras = ["a" * 500, "b" * 500, "c" * 200, "d" * 500]
    chunks = pdf.chunk_page(paras)
    assert all(len(c) <= pdf.CHUNK_MAX_CHARS for c in chunks)
    assert chunks[1].startswith("c" * 200)  # short paragraph carried as overlap


def test_parse_report_end_to_end(tmp_path):
    path = tmp_path / "t.pdf"
    doc = pymupdf.open()
    for i in range(1, 7):
        page = doc.new_page()
        page.insert_text((72, 40), "ACME Sustainability Report 2024")  # running header
        page.insert_text((72, 120), f"Scope 1 emissions fell {i * 10}% versus 2019.")
    doc.set_toc([[1, "Intro", 1], [1, "Emissions", 3]])
    doc.save(path)

    rep = pdf.parse_report(str(path), "acme", page_range="2-5")
    assert [p["page_no"] for p in rep.pages] == [2, 3, 4, 5]
    assert rep.pages[0]["section"] == "Intro" and rep.pages[1]["section"] == "Emissions"
    assert all("ACME Sustainability Report" not in p["text"] for p in rep.pages)
    assert rep.pages[0]["n_numeric_tokens"] >= 2
    assert len({c["chunk_id"] for c in rep.chunks}) == len(rep.chunks)
