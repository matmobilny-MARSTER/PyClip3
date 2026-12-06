"""Exact offline CLIP catalogue links; never emits ECU commands or configuration."""
from collections import Counter
import xml.etree.ElementTree as ET

MAX_XML = 16 * 1024**2

def checked_xml(payload):
    if not isinstance(payload, bytes) or len(payload) > MAX_XML:
        raise ValueError("Invalid XML input")
    clean = payload.replace(b"\0", b"").upper()
    if b"<!DOCTYPE" in clean or b"<!ENTITY" in clean:
        raise ValueError("Unsupported declarations")
    return ET.fromstring(payload)

def exact_topology_links(tcom, uces):
    vehicle, definitions = checked_xml(tcom), checked_xml(uces)
    if (vehicle.tag != "Vehicle" or vehicle.get("TCOM") != "67"
            or vehicle.get("vehTypeCode") != "X65" or definitions.tag != "Ecus"):
        raise ValueError("Wrong CLIP catalogue")
    def pair(node):
        return (node.get("name", "").strip(), node.get("doc", "").strip())
    references = [pair(node) for node in vehicle.iter("EcuRef")]
    entries = [pair(node) for node in definitions.iter("EcuData")]
    if not references or not entries or any(not name for name, _ in references):
        raise ValueError("Missing catalogue references")
    counts = Counter(entries)
    status = Counter("unmatched" if counts[r] == 0 else
                     "unique" if counts[r] == 1 else "ambiguous" for r in references)
    docs = {d for n, d in references if d}
    uniquely_linked_docs = {d for n, d in references if d and counts[n,d] == 1}
    return {"schema_version": 1, "platform": "X65", "tcom": 67,
            "definition_rows": len(entries), "references": len(references),
            "distinct_pairs": len(set(references)), "unique_matches": status["unique"],
            "ambiguous_matches": status["ambiguous"], "unmatched": status["unmatched"],
            "document_ids": len(docs), "linked_document_ids": len(uniquely_linked_docs),
            "blank_document_references": sum(not d for _, d in references),
            "document_contents_mapped": False, "physical_ecu_confirmed": False}
