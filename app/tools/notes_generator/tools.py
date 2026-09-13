import base64
import io
import os
from typing import Dict, List, Optional, Type, Union

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_google_genai import GoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from pydantic import BaseModel, Field

from app.services.logger import setup_logger

logger = setup_logger(__name__)

EXPORT_FORMATS = ("text", "pdf", "docx")


def read_text_file(file_path: str) -> str:
    # Get the directory containing the script file
    script_dir = os.path.dirname(os.path.abspath(__file__))

    # Combine the script directory with the relative file path
    absolute_file_path = os.path.join(script_dir, file_path)

    with open(absolute_file_path, 'r') as file:
        return file.read()


# Structured output models, one per supported page layout
class BulletPoints(BaseModel):
    title: str = Field(..., description="The title of the notes section")
    points: List[str] = Field(..., description="Key bullet points extracted from the content")


class Paragraph(BaseModel):
    title: str = Field(..., description="The title of the notes section")
    content: str = Field(..., description="A well-structured paragraph summarizing the content")


class Table(BaseModel):
    title: str = Field(..., description="The title of the table section")
    headers: List[str] = Field(..., description="Column headers for the table")
    rows: List[List[str]] = Field(..., description="Table rows containing structured data, each the same length as headers")


class GenerateNotesOutput(BaseModel):
    title: str = Field(..., description="Title of the generated notes")
    notes: Union[BulletPoints, Paragraph, Table] = Field(..., description="Structured notes generated based on the content")
    export_format: str = ""
    export_filename: str = ""
    export_content_base64: str = ""


# Maps a normalized page_layout value to its structured output model
LAYOUT_MODELS: Dict[str, Type[BaseModel]] = {
    "bullet_points": BulletPoints,
    "paragraph": Paragraph,
    "table": Table,
}


def normalize_layout(page_layout: str) -> str:
    return (page_layout or "").strip().lower().replace(" ", "_").replace("-", "_")


def sanitize_filename(title: str) -> str:
    cleaned = "".join(c if c.isalnum() or c in (" ", "-", "_") else "" for c in (title or "")).strip()
    cleaned = cleaned.replace(" ", "_")
    return cleaned or "notes"


def render_plain_text(output: GenerateNotesOutput) -> str:
    lines = [output.title, "=" * len(output.title), ""]
    notes = output.notes
    if isinstance(notes, BulletPoints):
        for point in notes.points:
            lines.append(f"- {point}")
    elif isinstance(notes, Paragraph):
        lines.append(notes.content)
    elif isinstance(notes, Table):
        lines.append(" | ".join(notes.headers))
        for row in notes.rows:
            lines.append(" | ".join(row))
    return "\n".join(lines).strip()


def export_to_pdf_bytes(output: GenerateNotesOutput) -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", size=16)
    pdf.multi_cell(0, 10, output.title)
    pdf.ln(2)
    pdf.set_font("Helvetica", size=12)

    notes = output.notes
    if isinstance(notes, BulletPoints):
        for point in notes.points:
            pdf.multi_cell(0, 7, f"- {point}")
    elif isinstance(notes, Paragraph):
        pdf.multi_cell(0, 7, notes.content)
    elif isinstance(notes, Table):
        pdf.set_font("Helvetica", "B", size=12)
        pdf.multi_cell(0, 7, " | ".join(notes.headers))
        pdf.set_font("Helvetica", size=12)
        for row in notes.rows:
            pdf.multi_cell(0, 7, " | ".join(row))

    # This project pins the legacy PyFPDF ("fpdf" on PyPI, not fpdf2), whose
    # output() only returns the document (instead of printing/writing it) when
    # dest='S' is passed explicitly, as a latin-1-encodable str.
    raw_output = pdf.output(dest="S")
    if isinstance(raw_output, (bytes, bytearray)):
        return bytes(raw_output)
    return raw_output.encode("latin-1")


def export_to_docx_bytes(output: GenerateNotesOutput) -> bytes:
    from docx import Document as DocxDocument

    document = DocxDocument()
    document.add_heading(output.title, level=1)

    notes = output.notes
    if isinstance(notes, BulletPoints):
        for point in notes.points:
            document.add_paragraph(point, style="List Bullet")
    elif isinstance(notes, Paragraph):
        document.add_paragraph(notes.content)
    elif isinstance(notes, Table):
        table = document.add_table(rows=1, cols=len(notes.headers))
        table.style = "Table Grid"
        for cell, header in zip(table.rows[0].cells, notes.headers):
            cell.text = header
        for row in notes.rows:
            cells = table.add_row().cells
            for cell, value in zip(cells, row):
                cell.text = value

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def apply_export(output: GenerateNotesOutput, export_format: Optional[str], verbose: bool = False) -> None:
    """Renders `output` into the requested export_format ("text", "pdf", or
    "docx") and stores it base64-encoded on the output object. A falsy or
    unrecognized export_format is a no-op, leaving the structured notes as
    the only output."""
    export_format = (export_format or "").strip().lower()
    if not export_format:
        return
    if export_format not in EXPORT_FORMATS:
        if verbose:
            logger.warning(f"Unsupported export_format '{export_format}', skipping export")
        return

    safe_title = sanitize_filename(output.title)

    if export_format == "text":
        content_bytes = render_plain_text(output).encode("utf-8")
        filename = f"{safe_title}.txt"
    elif export_format == "pdf":
        content_bytes = export_to_pdf_bytes(output)
        filename = f"{safe_title}.pdf"
    else:
        content_bytes = export_to_docx_bytes(output)
        filename = f"{safe_title}.docx"

    output.export_format = export_format
    output.export_filename = filename
    output.export_content_base64 = base64.b64encode(content_bytes).decode("utf-8")


class NoteGeneratorPipeline:
    """Generates structured study notes (bullet points, paragraph, or table)
    from direct text input and/or an uploaded file/URL, optionally focused on
    a topic, with optional export to plain text/PDF/DOCX."""

    def __init__(self, args=None, verbose: bool = False):
        self.args = args
        self.verbose = verbose
        self.model = GoogleGenerativeAI(model="gemini-1.5-pro")
        self.vectorstore_class = Chroma
        self.vectorstore = None
        self.retriever = None

    def compile_vectorstore(self, documents: List[Document]) -> None:
        """Creates a vector store for document retrieval."""
        if self.verbose:
            logger.info("Creating vectorstore from documents...")

        self.vectorstore = self.vectorstore_class.from_documents(
            documents,
            GoogleGenerativeAIEmbeddings(model="models/embedding-001")
        )
        self.retriever = self.vectorstore.as_retriever()

        if self.verbose:
            logger.info("Vectorstore and retriever created successfully.")

    def generate_context(self, query: str) -> str:
        """Retrieves relevant context from the vector database."""
        docs = self.retriever.invoke(query)
        return "\n\n".join(doc.page_content for doc in docs)

    def compile_pipeline(self, parser: JsonOutputParser, has_context: bool):
        """Builds the prompt -> model -> parser chain, picking the
        with-context or without-context template depending on whether any
        retrieved document context is available."""
        if has_context:
            template_file = "prompt/with_context.txt"
            input_variables = ["layout", "focus", "content", "context", "lang"]
        else:
            template_file = "prompt/without_context.txt"
            input_variables = ["layout", "focus", "content", "lang"]

        prompt = PromptTemplate(
            template=read_text_file(template_file),
            input_variables=input_variables,
            partial_variables={"format_instructions": parser.get_format_instructions()},
        )
        return prompt | self.model | parser

    def generate_notes(self, documents: Optional[List[Document]]) -> GenerateNotesOutput:
        """Generates notes based on the selected layout."""
        layout = normalize_layout(self.args.page_layout)
        selected_format = LAYOUT_MODELS.get(layout)
        if selected_format is None:
            raise ValueError(
                f"Unsupported page_layout '{self.args.page_layout}'. "
                f"Must be one of: {', '.join(LAYOUT_MODELS)}."
            )

        context = ""
        if documents:
            self.compile_vectorstore(documents)
            query = self.args.focus or "Provide general context for the topic to create notes."
            context = self.generate_context(query)

        parser = JsonOutputParser(pydantic_object=selected_format)
        pipeline = self.compile_pipeline(parser, has_context=bool(context))

        inputs = {
            "layout": layout,
            "focus": self.args.focus or "",
            "content": self.args.text_input or "",
            "context": context,
            "lang": self.args.lang or "en",
        }

        try:
            result = pipeline.invoke(inputs)
            notes = selected_format(**result)
            output = GenerateNotesOutput(title=notes.title, notes=notes)

            if self.verbose:
                logger.info("Notes successfully generated.")
        except Exception as e:
            logger.error(f"Error generating notes: {e}")
            raise ValueError("Failed to generate notes.")

        apply_export(output, getattr(self.args, "export_format", ""), verbose=self.verbose)

        return output
