import pytest
from app.tools.notes_generator.core import executor
from app.tools.notes_generator.tools import GenerateNotesOutput, BulletPoints, Paragraph, Table

base_attributes = {
    "focus": "Summarize the key steps of photosynthesis.",
    "page_layout": "bullet points",
    "text_input": "Photosynthesis is a process used by plants to convert sunlight into energy.",
    "file_type": "",
    "file_url": "",
    "lang": "en",
}


# Test the executor function (Integration test - requires GOOGLE_API_KEY)
def test_executor_normal_operation():
    """Test the executor function with valid inputs."""
    result = executor(
        focus=base_attributes["focus"],
        page_layout=base_attributes["page_layout"],
        text_input=base_attributes["text_input"],
        file_type=base_attributes["file_type"],
        file_url=base_attributes["file_url"],
        lang=base_attributes["lang"],
        verbose=False
    )

    assert isinstance(result, GenerateNotesOutput)
    assert hasattr(result, "title")
    assert hasattr(result, "notes")
    assert isinstance(result.notes, BulletPoints)


def test_executor_paragraph_layout():
    """Test the executor function with the paragraph layout."""
    result = executor(
        focus=base_attributes["focus"],
        page_layout="paragraph",
        text_input=base_attributes["text_input"],
        file_type=base_attributes["file_type"],
        file_url=base_attributes["file_url"],
        lang=base_attributes["lang"],
        verbose=False
    )

    assert isinstance(result, GenerateNotesOutput)
    assert isinstance(result.notes, Paragraph)


def test_executor_table_layout():
    """Test the executor function with the table layout."""
    result = executor(
        focus=base_attributes["focus"],
        page_layout="table",
        text_input=base_attributes["text_input"],
        file_type=base_attributes["file_type"],
        file_url=base_attributes["file_url"],
        lang=base_attributes["lang"],
        verbose=False
    )

    assert isinstance(result, GenerateNotesOutput)
    assert isinstance(result.notes, Table)


def test_executor_with_export_format():
    """Test that requesting an export_format attaches a base64-encoded export."""
    result = executor(
        focus=base_attributes["focus"],
        page_layout=base_attributes["page_layout"],
        text_input=base_attributes["text_input"],
        file_type=base_attributes["file_type"],
        file_url=base_attributes["file_url"],
        lang=base_attributes["lang"],
        export_format="pdf",
        verbose=False
    )

    assert isinstance(result, GenerateNotesOutput)
    assert result.export_format == "pdf"
    assert result.export_filename.endswith(".pdf")
    assert result.export_content_base64


def test_executor_no_page_layout():
    """Test the executor function with no page layout provided."""
    with pytest.raises(ValueError, match="No page layout provided for note generation."):
        executor(
            focus=base_attributes["focus"],
            page_layout="",
            text_input=base_attributes["text_input"],
            file_type=base_attributes["file_type"],
            file_url=base_attributes["file_url"],
            lang=base_attributes["lang"],
            verbose=False
        )


def test_executor_no_input():
    """Test the executor function with no input provided."""
    with pytest.raises(ValueError, match="No input provided for note generation."):
        executor(
            focus="",
            page_layout=base_attributes["page_layout"],
            text_input="",
            file_type="",
            file_url="",
            lang=base_attributes["lang"],
            verbose=False
        )


def test_executor_no_filetype_error():
    """Test the executor function without a file type."""
    with pytest.raises(ValueError, match="Error in executor: No file type provided for document loading."):
        executor(
            focus=base_attributes["focus"],
            page_layout=base_attributes["page_layout"],
            text_input="",
            file_type="",
            file_url="https://filesamples.com/samples/document/pdf/sample1.pdf",
            lang=base_attributes["lang"],
            verbose=False
        )


def test_executor_loader_error():
    """Test the executor function with an invalid file type and file URL."""
    with pytest.raises(ValueError, match="Error in executor: Document loading failed"):
        executor(
            focus=base_attributes["focus"],
            page_layout=base_attributes["page_layout"],
            text_input="",
            file_type="Invalid",
            file_url="Invalid_url",
            lang=base_attributes["lang"],
            verbose=False
        )


def test_executor_invalid_page_layout():
    """An unsupported page_layout should raise a clear ValueError."""
    with pytest.raises(ValueError, match="Unsupported page_layout"):
        executor(
            focus=base_attributes["focus"],
            page_layout="not_a_real_layout",
            text_input=base_attributes["text_input"],
            file_type=base_attributes["file_type"],
            file_url=base_attributes["file_url"],
            lang=base_attributes["lang"],
            verbose=False
        )
