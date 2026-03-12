from draft_generator import generate_draft

pdf_path, docx_path = generate_draft(
    topic="AI applications in power grid fault diagnosis",
    academic_level="research_paper",
    language="en",
    verbose=True
)

print("PDF:", pdf_path)
print("DOCX:", docx_path)