"""Text helpers shared by the catalog and the blog."""

import re
import unicodedata


def slugify(title: str) -> str:
    """URL slug of a title (see SPEC.md)."""
    decomposed = unicodedata.normalize("NFKD", title)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", without_accents.lower()).strip("-")
    return slug or "untitled"
