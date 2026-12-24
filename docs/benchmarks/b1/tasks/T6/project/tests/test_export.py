from export import to_csv


def test_R1_header_and_rows_in_order():
    rows = [{"name": "ana", "city": "Madrid"}, {"name": "bob", "city": "Lyon"}]
    lines = to_csv(rows, ["name", "city"]).splitlines()
    assert lines == ["name,city", "ana,Madrid", "bob,Lyon"]
