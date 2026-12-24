"""Product catalog URLs."""

import re

from textutil import slugify


def product_url(name: str, sku: str) -> str:
    slug = re.sub(r"-+", "-", slugify(name)).strip("-")
    return f"/p/{slug}-{sku.lower()}"
