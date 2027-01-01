"""Separate display text from inert Python examples without evaluating either."""


def parts(doc):
    prose, examples = [], []
    transcript = section = False
    fence = ""
    lines = doc.splitlines()
    for index, line in enumerate(lines):
        text = line.strip()
        if fence:
            examples.append(line)
            if text.startswith(fence):
                fence = ""
            continue
        if text.startswith(("```", "~~~")):
            fence = text[:3]
            examples.append(line)
            continue
        if not text:
            transcript = False
        elif text == ">>>" or text.startswith(">>> "):
            transcript = True
        elif not transcript and not line[0].isspace():
            # Google, NumPy and Markdown sections end at a peer heading.
            following = lines[index + 1].strip() if index + 1 < len(lines) else ""
            underlined = len(following) >= 3 and set(following) in ({"-"}, {"="})
            if underlined or text.startswith("#") or text.endswith(":"):
                heading = text.lstrip("#").strip().rstrip(":").casefold()
                section = heading in ("example", "examples", "usage examples")
        target = examples if section or transcript else prose
        if text or (target and target[-1]):
            target.append(line.rstrip())
    return "\n".join(prose).strip(), "\n".join(examples).strip()
