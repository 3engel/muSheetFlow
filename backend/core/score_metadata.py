"""Read and write the score fields used by the split and export pipelines."""
import re
from xml.etree import ElementTree as ET

_DC = "http://purl.org/dc/elements/1.1/"
_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
_SCORE = "https://github.com/3engel/muSheetFlow/ns/score/1.0/"
_XMP = "adobe:ns:meta/"
_XML_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
for _prefix, _namespace in (("x", _XMP), ("rdf", _RDF), ("dc", _DC), ("msf", _SCORE)):
    ET.register_namespace(_prefix, _namespace)


def _tag(namespace, name):
    return f"{{{namespace}}}{name}"


def read_score_metadata(pdf):
    metadata = pdf.metadata or {}
    xmp = pdf.get_xml_metadata()
    values = {}
    if xmp:
        try:
            root = ET.fromstring(xmp)
        except ET.ParseError:
            pass
        else:
            for key, namespace, tag in (
                ("title", _DC, "title"), ("composer", _DC, "creator"),
                ("arranger", _SCORE, "arranger"), ("publisher", _DC, "publisher"),
            ):
                field = root.find(f".//{_tag(namespace, tag)}")
                if field is not None:
                    values[key] = next((text.strip() for text in field.itertext() if text.strip()), "")
    for key, pdf_field in (("title", "title"), ("composer", "author")):
        if (metadata.get(pdf_field) or "").strip():
            values[key] = metadata[pdf_field].strip()
    return {key: value for key, value in values.items() if value}


def write_score_metadata(pdf, fields, instrument=""):
    fields = {key: _XML_CONTROL.sub("", value) for key, value in fields.items()}
    metadata = pdf.metadata or {}
    for key, pdf_field in (("title", "title"), ("composer", "author")):
        if key in fields:
            metadata[pdf_field] = fields[key]
    if instrument:
        metadata["subject"] = instrument
        metadata["keywords"] = instrument
    pdf.set_metadata(metadata)

    root = ET.Element(_tag(_XMP, "xmpmeta"))
    rdf = ET.SubElement(root, _tag(_RDF, "RDF"))
    description = ET.SubElement(rdf, _tag(_RDF, "Description"), {_tag(_RDF, "about"): ""})
    for key, namespace, tag, container in (
        ("title", _DC, "title", "Alt"), ("composer", _DC, "creator", "Seq"),
        ("publisher", _DC, "publisher", "Bag"), ("arranger", _SCORE, "arranger", None),
    ):
        value = fields.get(key)
        if not value:
            continue
        field = ET.SubElement(description, _tag(namespace, tag))
        if container:
            wrapper = ET.SubElement(field, _tag(_RDF, container))
            field = ET.SubElement(wrapper, _tag(_RDF, "li"))
            if container == "Alt":
                field.set("{http://www.w3.org/XML/1998/namespace}lang", "x-default")
        field.text = value
    pdf.set_xml_metadata(ET.tostring(root, encoding="unicode"))
