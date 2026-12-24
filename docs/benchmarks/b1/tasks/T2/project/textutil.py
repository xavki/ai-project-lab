"""Text helpers shared by the catalog and the blog."""

import re


def slugify(title: str) -> str:
    """URL slug of a title."""
    return re.sub(r"[^a-z0-9]", "-", title.lower())
