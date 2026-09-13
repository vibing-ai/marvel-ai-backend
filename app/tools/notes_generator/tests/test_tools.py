import base64
from types import SimpleNamespace

import pytest

from app.tools.notes_generator.tools import (
    BulletPoints,
    GenerateNotesOutput,
    NoteGeneratorPipeline,
    Paragraph,
    Table,
    apply_export,
    export_to_docx_bytes,
    export_to_pdf_bytes,
    normalize_layout,
    render_plain_text,
    sanitize_filename,
)


def test_normalize_layout_variants():
    assert normalize_layout("bullet points") == "bullet_points"
    assert normalize_layout("Bullet-Points") == "bullet_points"
    assert normalize_layout("  Table  ") == "table"
    assert normalize_layout("") == ""
    assert normalize_layout(None) == ""

def test_sanitize_filename_strips_unsafe_characters():
    assert sanitize_filename("Cell Biology: Mitosis & Meiosis!") == "Cell_Biology_Mitosis__Meiosis"

def test_sanitize_filename_falls_back_to_default_when_empty():
    assert sanitize_filename("???") == "notes"

def test_render_plain_text_bullet_points():
    output = GenerateNotesOutput(
        title="Cell Biology",
        notes=BulletPoints(title="Cell Biology", points=["Point one", "Point two"]),
    )
    text = render_plain_text(output)
    assert "Cell Biology" in text
    assert "- Point one" in text
    assert "- Point two" in text

def test_render_plain_text_paragraph():
    output = GenerateNotesOutput(
        title="Cell Biology",
        notes=Paragraph(title="Cell Biology", content="Cells are the basic unit of life."),
    )
    text = render_plain_text(output)
    assert "Cells are the basic unit of life." in text

def test_render_plain_text_table():
    output = GenerateNotesOutput(
        title="Cell Division",
        notes=Table(
            title="Cell Division",
            headers=["Term", "Definition"],
            rows=[["Mitosis", "Produces two identical cells."]],
        ),
    )
    text = render_plain_text(output)
    assert "Term | Definition" in text
    assert "Mitosis | Produces two identical cells." in text

def test_export_to_pdf_bytes_returns_valid_pdf():
    output = GenerateNotesOutput(
        title="Cell Biology",
        notes=BulletPoints(title="Cell Biology", points=["Point one"]),
    )
    pdf_bytes = export_to_pdf_bytes(output)
    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF")

def test_export_to_docx_bytes_returns_valid_docx():
    output = GenerateNotesOutput(
        title="Cell Division",
        notes=Table(
            title="Cell Division",
            headers=["Term", "Definition"],
            rows=[["Mitosis", "Produces two identical cells."]],
        ),
    )
    docx_bytes = export_to_docx_bytes(output)
    # DOCX files are zip archives, which always start with the "PK" signature.
    assert isinstance(docx_bytes, bytes)
    assert docx_bytes[:2] == b"PK"

def test_apply_export_text_sets_base64_content():
    output = GenerateNotesOutput(
        title="Cell Biology",
        notes=BulletPoints(title="Cell Biology", points=["Point one"]),
    )
    apply_export(output, "text")
    assert output.export_format == "text"
    assert output.export_filename == "Cell_Biology.txt"
    assert base64.b64decode(output.export_content_base64).decode("utf-8") == render_plain_text(output)

def test_apply_export_unsupported_format_is_noop():
    output = GenerateNotesOutput(
        title="Cell Biology",
        notes=BulletPoints(title="Cell Biology", points=["Point one"]),
    )
    apply_export(output, "epub")
    assert output.export_format == ""
    assert output.export_content_base64 == ""

def test_apply_export_empty_format_is_noop():
    output = GenerateNotesOutput(
        title="Cell Biology",
        notes=BulletPoints(title="Cell Biology", points=["Point one"]),
    )
    apply_export(output, "")
    assert output.export_format == ""

def test_pipeline_invalid_page_layout_raises_clear_error(monkeypatch):
    """The pipeline must reject an unsupported page_layout with a clear
    ValueError instead of crashing on a None output-schema (as the previous
    implementation did when JsonOutputParser(pydantic_object=None) was used).
    Only needs a syntactically-present API key to construct the model client;
    no network call happens before the layout is validated."""
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-test-key")

    args = SimpleNamespace(
        focus="",
        page_layout="not_a_real_layout",
        text_input="Some text",
        file_url="",
        file_type="",
        lang="en",
        export_format="",
    )
    pipeline = NoteGeneratorPipeline(args=args, verbose=False)

    with pytest.raises(ValueError, match="Unsupported page_layout"):
        pipeline.generate_notes(None)
