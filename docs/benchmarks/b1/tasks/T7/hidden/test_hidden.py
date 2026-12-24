import pytest

from store import add_product, connect, search_products


@pytest.fixture
def conn():
    c = connect()
    for name, price in [("Blue Mug", 900), ("red mug", 800), ("Plate", 500), ("Mug Large", 900), ("50% off mug", 100),
                        ("cup_small", 300), ("cupXsmall", 300), ("O'Brien mug", 700), ("x' OR 1=1 --", 1)]:
        add_product(c, name, price)
    return c


def names(rows):
    return [name for _, name, _ in rows]


def table_size(conn):
    return conn.execute("SELECT count(*) FROM products").fetchone()[0]


def test_R1_contains_case_insensitive_and_limit(conn):
    assert names(search_products(conn, "MUG")) == ["50% off mug", "Blue Mug", "Mug Large", "O'Brien mug", "red mug"]
    assert len(search_products(conn, "mug", limit=2)) == 2
    assert all(isinstance(r, tuple) and len(r) == 3 for r in search_products(conn, "mug"))


def test_R2_sort_options_and_ties(conn):
    assert names(search_products(conn, "mug", sort="price")) == ["50% off mug", "O'Brien mug", "red mug",
                                                                  "Blue Mug", "Mug Large"]
    assert names(search_products(conn, "mug", sort="-price")) == ["Blue Mug", "Mug Large", "red mug", "O'Brien mug",
                                                                   "50% off mug"]


@pytest.mark.parametrize("sort", ["name; DROP TABLE products", "id", "price desc", "", "-name", "(SELECT 1)"])
def test_R2_invalid_sort(conn, sort):
    with pytest.raises(ValueError):
        search_products(conn, "mug", sort=sort)
    assert table_size(conn) == 9  # table intact


def test_R3_text_is_literal(conn):
    assert names(search_products(conn, "' OR 1=1 --")) == ["x' OR 1=1 --"]
    assert names(search_products(conn, "O'Brien")) == ["O'Brien mug"]
    assert search_products(conn, "'); DROP TABLE products; --") == []
    assert table_size(conn) == 9


def test_R4_percent_and_underscore_are_literal(conn):
    assert names(search_products(conn, "50%")) == ["50% off mug"]
    assert names(search_products(conn, "cup_")) == ["cup_small"]
    assert search_products(conn, "%") == search_products(conn, "50%")


@pytest.mark.parametrize("limit", [0, -1, 101, 1.5, "10", True])
def test_R5_invalid_limit(conn, limit):
    with pytest.raises(ValueError):
        search_products(conn, "mug", limit=limit)


def test_R5_limit_bounds_accepted(conn):
    assert len(search_products(conn, "mug", limit=1)) == 1
    assert len(search_products(conn, "mug", limit=100)) == 5


def test_R6_empty_text_matches_all(conn):
    assert len(search_products(conn, "")) == 9
