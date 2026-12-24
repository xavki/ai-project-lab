from store import add_product, connect, search_products


def test_R1_search_by_name():
    conn = connect()
    add_product(conn, "Blue Mug", 900)
    add_product(conn, "Red mug", 800)
    add_product(conn, "Plate", 500)
    assert [name for _, name, _ in search_products(conn, "mug")] == ["Blue Mug", "Red mug"]
