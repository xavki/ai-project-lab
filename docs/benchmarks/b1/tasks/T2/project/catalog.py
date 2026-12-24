"""Product catalog URLs."""

from textutil import slugify


def product_url(name: str, sku: str) -> str:
    return f"/p/{slugify(name)}-{sku.lower()}"
