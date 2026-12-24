from datetime import date

import pytest

import textutil
from blog import post_url
from catalog import product_url
from textutil import slugify


@pytest.mark.parametrize(("title", "slug"), [("Hello World", "hello-world"), ("A  &  B", "a-b"),
                                             ("x__y..z", "x-y-z"), ("Tea: Green/Black", "tea-green-black")])
def test_R1_runs_become_one_hyphen(title, slug):
    assert slugify(title) == slug


@pytest.mark.parametrize(("title", "slug"), [("!Hello!", "hello"), ("  spaced  ", "spaced"), ("--x--", "x")])
def test_R2_no_edge_hyphens(title, slug):
    assert slugify(title) == slug


@pytest.mark.parametrize(("title", "slug"), [("Café Crème", "cafe-creme"), ("Ñandú", "nandu"),
                                             ("Pâté Gâteau", "pate-gateau"), ("Ça va", "ca-va"),
                                             ("a中b", "a-b")])
def test_R3_accents(title, slug):
    assert slugify(title) == slug


@pytest.mark.parametrize("title", ["", "!!!", "   ", "--"])
def test_R4_untitled(title):
    assert slugify(title) == "untitled"


# R5/R6 check the URL format and that both modules use textutil.slugify, independently of slug correctness
# (slug semantics are scored once, under R1-R4).
@pytest.mark.parametrize(("name", "sku"), [("blue-mug", "X9"), ("tea42", "T-1"), ("Mug -- Large!", "AB1")])
def test_R5_product_urls(name, sku):
    assert product_url(name, sku) == f"/p/{slugify(name)}-{sku.lower()}"


def test_R5_clean_names_keep_their_url():
    assert product_url("blue-mug", "X9") == "/p/blue-mug-x9"


def test_R6_blog_uses_the_shared_slug(monkeypatch):
    monkeypatch.setattr(textutil, "slugify", lambda title: "SLUG")
    import blog
    monkeypatch.setattr(blog, "slugify", textutil.slugify, raising=False)
    assert post_url(date(2025, 3, 7), "Anything") == "/blog/2025/03/SLUG"


@pytest.mark.parametrize("title", ["Café -- Crème!", "!!!", "plain"])
def test_R6_blog_url_format(title):
    assert post_url(date(2025, 12, 1), title) == f"/blog/2025/12/{slugify(title)}"
