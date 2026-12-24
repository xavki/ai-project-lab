"""Blog URLs."""

from datetime import date

from textutil import slugify


def post_url(published: date, title: str) -> str:
    return f"/blog/{published:%Y}/{published:%m}/{slugify(title)}"
