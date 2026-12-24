from catalog import product_url


def test_R1_punctuation_collapses():
    assert product_url("Mug -- Large!", "AB1") == "/p/mug-large-ab1"


def test_R5_clean_name_unchanged():
    assert product_url("blue-mug", "X9") == "/p/blue-mug-x9"
