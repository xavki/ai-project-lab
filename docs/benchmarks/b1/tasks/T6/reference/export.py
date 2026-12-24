"""Report export."""


def _field(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if any(ch in text for ch in ',"\r\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


def to_csv(rows: list[dict], columns: list[str]) -> str:
    """RFC 4180 CSV of `rows` restricted to `columns`. See SPEC.md."""
    lines = [",".join(_field(c) for c in columns)]
    lines += [",".join(_field(row.get(c)) for c in columns) for row in rows]
    return "".join(line + "\r\n" for line in lines)
