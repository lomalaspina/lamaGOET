"""Shared reflection-selection syntax for the GUI and all native job writers."""
import re


def parse_omit_reflections(text: str) -> list[tuple[int, int, int]]:
    tokens = [t for t in re.split(r"[\s,;]+", text.strip()) if t]
    try:
        values = [int(t) for t in tokens]
    except ValueError:
        raise ValueError("Omit reflections: use whole numbers only, as h k l triples.") from None
    if len(values) % 3:
        raise ValueError("Omit reflections: the list must contain whole h k l triples.")
    triples = [tuple(values[i:i + 3]) for i in range(0, len(values), 3)]
    if (0, 0, 0) in triples:
        raise ValueError("Omit reflections: 0 0 0 is not a reflection.")
    return triples


def format_omit_reflections(text: str) -> str:
    """One triple per line for display; keep invalid saved input for correction."""
    try:
        triples = parse_omit_reflections(text)
    except ValueError:
        return text
    return "\n".join(f"{h} {k} {l}" for h, k, l in triples)


def omit_reflections_keyword(text: str) -> str:
    triples = parse_omit_reflections(text)
    if not triples:
        return ""
    return "omit_reflections= { " + " ".join(f"{h} {k} {l}" for h, k, l in triples) + " }"
