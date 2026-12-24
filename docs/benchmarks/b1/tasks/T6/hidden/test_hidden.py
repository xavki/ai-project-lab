from export import to_csv

# Each requirement is checked on its own: only R3 looks at the line separator.


def records(out):
    return out.replace("\r\n", "\n").rstrip("\n").split("\n")


def test_R1_column_order_follows_columns():
    rows = [{"b": "w", "a": "v"}, {"a": "x", "b": "y"}]  # strings: number formatting is R5
    assert records(to_csv(rows, ["a", "b"])) == ["a,b", "v,w", "x,y"]


def test_R2_quoting():
    rows = [{"t": "a,b"}, {"t": 'He said "hi"'}, {"t": "plain"}]
    assert records(to_csv(rows, ["t"])) == ["t", '"a,b"', '"He said ""hi"""', "plain"]


def test_R2_newlines_inside_a_field_are_quoted():
    assert '"line1\nline2"' in to_csv([{"t": "line1\nline2"}], ["t"])
    assert '"cr\rhere"' in to_csv([{"t": "cr\rhere"}], ["t"])


def test_R2_header_is_quoted_too_when_needed():
    assert records(to_csv([], ["a,b", "c"])) == ['"a,b",c']


def test_R3_crlf_and_trailing_crlf():
    assert to_csv([{"x": "v"}], ["x"]) == "x\r\nv\r\n"
    assert to_csv([], ["x", "y"]) == "x,y\r\n"


def test_R4_missing_and_none():
    assert records(to_csv([{"a": None}, {"b": "v"}], ["a", "b"])) == ["a,b", ",", ",v"]


def test_R5_numbers_and_booleans():
    out = to_csv([{"i": 3, "f": 2.5, "t": True, "u": False}], ["i", "f", "t", "u"])
    assert records(out) == ["i,f,t,u", "3,2.5,true,false"]


def test_R6_extra_keys_ignored():
    assert records(to_csv([{"a": "v", "secret": "x"}], ["a"])) == ["a", "v"]
