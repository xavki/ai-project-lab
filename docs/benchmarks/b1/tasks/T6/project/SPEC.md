# CSV export of report rows

Implement `to_csv(rows, columns) -> str` in `export.py`. `rows` is a list of dicts, `columns` a list of column names.
The output follows RFC 4180 and must be produced with plain string handling or the standard library.

- R1. The first line is the header with `columns` in the given order; then one line per row, in the order of `rows`,
  with the values of `columns` in that order.
- R2. A field that contains a comma, a double quote, a carriage return or a line feed is enclosed in double quotes,
  and double quotes inside it are doubled (`He said "hi"` -> `"He said ""hi"""`). Other fields are not quoted.
- R3. Lines are separated by CRLF (`"\r\n"`), and the output ends with CRLF (also when there are no rows: the header
  line plus CRLF).
- R4. A column missing from a row, or a `None` value, produces an empty field.
- R5. Integers and floats are written with `str()`; `True`/`False` are written as `true`/`false`.
- R6. Keys of a row that are not in `columns` are ignored.
