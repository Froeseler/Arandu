"""Worker Docling CPU, importado somente no ambiente opcional."""
import json
from pathlib import Path
import sys

def text_pages(document, text_type, expected):
    """Somente itens textuais com página inequívoca; sem serialização de tabelas/figuras."""
    pages = {page: [] for page in expected}
    uncertain = set()
    for item, _ in document.iterate_items(traverse_pictures=False):
        if not isinstance(item,text_type) or not item.text.strip():
            continue
        refs = {ref.page_no for ref in item.prov}
        if not refs:
            # Sem proveniência, não publique um texto potencialmente incompleto.
            return {str(page): "" for page in sorted(expected)}
        if not refs <= expected:
            raise RuntimeError("Proveniência fora do intervalo físico solicitado.")
        if len(refs)!=1:
            uncertain.update(refs)
            continue
        label=getattr(item,"label",None)
        label=getattr(label,"value",label)
        text=item.text
        if label in ("section_header","title") and "\n" not in text.strip():
            level=getattr(item,"level",1)
            if type(level) is not int: level=1
            text="#"*max(1,min(level,6))+" "+text.strip()
        pages[next(iter(refs))].append(text)
    return {str(page): "" if page in uncertain else "\n\n".join(pages[page])
            for page in sorted(expected)}

def main():
    source, artifacts, start, end, output = sys.argv[1:]
    from docling.datamodel.base_models import InputFormat, ConversionStatus
    from docling_core.types.doc import TextItem
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.datamodel.accelerator_options import AcceleratorOptions, AcceleratorDevice
    from docling.document_converter import DocumentConverter, PdfFormatOption
    first, last = int(start), int(end)
    options = PdfPipelineOptions(
        artifacts_path=Path(artifacts), do_ocr=False, do_table_structure=False,
        do_picture_classification=False, do_picture_description=False,
        generate_picture_images=False, generate_page_images=False,
        enable_remote_services=False, allow_external_plugins=False,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU),
    )
    converter = DocumentConverter(allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    result = converter.convert(Path(source), page_range=(first,last), raises_on_error=True)
    if result.status != ConversionStatus.SUCCESS:
        raise RuntimeError("Conversão textual incompleta.")
    document = result.document
    expected = set(range(first,last+1))
    if set(document.pages) != expected:
        raise RuntimeError("Conversor retornou páginas físicas inesperadas.")
    pages = text_pages(document, TextItem, expected)
    Path(output).write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")

if __name__ == "__main__":
    main()
