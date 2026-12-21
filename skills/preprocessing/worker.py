"""Worker Docling CPU, importado somente no ambiente opcional."""
import json
from pathlib import Path
import sys

def main():
    source, artifacts, start, end, output = sys.argv[1:]
    from docling.datamodel.base_models import InputFormat, ConversionStatus
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.datamodel.accelerator_options import AcceleratorOptions, AcceleratorDevice
    from docling.document_converter import DocumentConverter, PdfFormatOption
    first, last = int(start), int(end)
    options = PdfPipelineOptions(
        artifacts_path=Path(artifacts), do_ocr=False, do_table_structure=True,
        enable_remote_services=False, allow_external_plugins=False,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU),
    )
    converter = DocumentConverter(allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    result = converter.convert(Path(source), page_range=(first,last), raises_on_error=True)
    if result.status != ConversionStatus.SUCCESS:
        raise RuntimeError("Conversão estrutural incompleta.")
    document = result.document
    expected = set(range(first,last+1))
    if set(document.pages) != expected:
        raise RuntimeError("Conversor retornou páginas físicas inesperadas.")
    pages = {str(page): document.export_to_markdown(page_no=page, image_placeholder="")
             for page in sorted(expected)}
    Path(output).write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")

if __name__ == "__main__":
    main()
