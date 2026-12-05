"""
A typed query with a digit the keyboard does not usually produce.

"ROE > ²" (a superscript two, which is what pasting "m²" or a footnote mark
leaves behind) made the tokenizer take a None for a number: AttributeError,
which the endpoint reports as 503 "Could not read the tables". The tables were
fine. It is a query that cannot be read, and is now answered as one.
"""
import pytest

import fundamentals_query as Q


@pytest.mark.parametrize("text,at", [
    ("ROE > ²", 6),                 # superscript two
    ("ROE > ³ AND ROCE > 5", 6),    # superscript three, with more after it
    ("ROE > ①", 6),                 # a circled one
    ("ROE > ₅", 6),                 # subscript five
    ("²", 0),
    ("ROE ² > 5", 4),               # the same, where a name is still being read
    ("ROE १५ years > 5", 4),        # Devanagari digits inside a name
    ("Sales growth ٣ years > 5", 13),
])
def test_an_odd_numeral_is_a_query_error_that_says_where(text, at):
    with pytest.raises(Q.QueryError) as e:
        Q.parse(text)
    assert e.value.position == at
    assert "0 to 9" in e.value.message and text[at] in e.value.message


def test_plain_numbers_are_read_as_before():
    assert Q.tokenize("ROE > 15")[-1][:2] == ("NUM", 15.0)
    assert Q.tokenize("Market cap > 1,000 cr")[-1][:2] == ("NUM", 1000.0)
    assert Q.tokenize("ROE > .5")[-1][:2] == ("NUM", 0.5)
    assert Q.tokenize("ROE 3 years > 12.5%")[-1][:2] == ("NUM", 12.5)


def test_the_endpoint_answers_400_not_503(monkeypatch):
    import main
    monkeypatch.setattr(main.fundamentals_query, "snapshot",
                        lambda *a, **k: pytest.fail("the tables were read for a query that cannot be"))
    out = main.fundamentals_query_run(q="ROE > ²", sort="", order="desc", limit=50, offset=0, columns="")
    assert out.status_code == 400
    assert b"0 to 9" in out.body
