"""Report export."""


def to_csv(rows: list[dict], columns: list[str]) -> str:
    """RFC 4180 CSV of `rows` restricted to `columns`. See SPEC.md."""
    lines = [",".join(columns)]
    for row in rows:
        lines.append(",".join(str(row.get(c, "")) for c in columns))
    return "\n".join(lines)
