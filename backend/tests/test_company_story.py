"""What the stock page's About card says a company sells.

The card is read by people deciding whether they understand a business, so a
wrong card is worse than a thin one. What is pinned here:

  · PLACES ARE NOT PRODUCTS. "operates in the United States, Europe, Japan,
    India, and internationally" used to become three product cards named
    Europe, Japan and Internationally.
  · A DIVISION'S NAME IS KEPT WHOLE. "Contract Development and Manufacturing
    Organization" is one division, not two cut at the "and".
  · WHEN NOTHING USABLE CAN BE READ, the industry's usual lines are shown, not
    a card named after the industry or a single stray phrase.
  · A CURATED COMPANY IS RETURNED AS WRITTEN, and a copy of it, so a caller
    cannot edit the table.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import company_story as C  # noqa: E402

PIRAMAL = (
    "Piramal Pharma Limited operates as a pharmaceutical company in the United States, Europe, Japan, "
    "India, and internationally. The company offers a portfolio of pharmaceutical products and services "
    "through global development and manufacturing facilities. It operates through Contract Development "
    "and Manufacturing Organization, Complex Hospital Generics, and India Consumer Healthcare segments. "
    "The company was incorporated in 2020 and is based in Mumbai, India."
)


def names(story):
    return [p["name"] for p in story["products"]]


def test_places_are_not_products():
    story = C.build_story("XPHARMA", "Xeno Pharma Limited", "Healthcare",
                          "Drug Manufacturers - Specialty & Generic", PIRAMAL)
    got = names(story)
    for place in ("Europe", "Japan", "Internationally", "United States"):
        assert place not in got
    assert got == ["Contract Development and Manufacturing Organization",
                   "Complex Hospital Generics", "India Consumer Healthcare"]
    assert story["visual_theme"] == "pharma"


def test_a_list_of_places_alone_falls_back_to_the_industry():
    story = C.build_story("Y", "Y Limited", "Healthcare", "Drug Manufacturers",
                          "Y Limited sells its products in Europe, Japan, and internationally.")
    assert names(story) == [n for n, _, _ in C._THEME_FALLBACK_PRODUCTS["pharma"]]


def test_real_products_are_still_read():
    story = C.build_story("ACME", "Acme Limited", "Industrials", "Steel",
                          "Acme manufactures and sells steel pipes, galvanised tubes, and scaffolding systems in India.")
    assert names(story) == ["Steel pipes", "Galvanised tubes", "Scaffolding systems"]


def test_two_divisions_joined_by_and_with_no_commas():
    story = C.build_story("PV", "PV Limited", "Industrials", "Machinery",
                          "PV Limited operates through Pumps and Valves segments.")
    assert names(story) == ["Pumps", "Valves"]


def test_nothing_readable_gives_the_industrys_lines_not_one_stray_card():
    story = C.build_story("Q", "Q Limited", "Technology", "Information Technology Services",
                          "Q Limited engages in the business of technology.")
    assert len(story["products"]) >= 2
    assert names(story) == [n for n, _, _ in C._THEME_FALLBACK_PRODUCTS["it"]]


def test_no_description_at_all():
    story = C.build_story("Z", "Z Limited", "Financial Services", "Banks - Regional", None)
    assert story["visual_theme"] == "bank"
    assert story["simple_summary"] and story["how_it_earns"] and story["customers"]
    assert len(story["products"]) >= 2


def test_curated_company_as_written_and_copied():
    story = C.build_story("PPLPHARMA.NS")
    assert story["curated"] is True and story["visual_theme"] == "pharma"
    assert names(story) == ["Contract Drug Making (CDMO)", "Hospital Generics", "Consumer Healthcare"]
    story["products"][0]["name"] = "changed"
    story["customers"].append("changed")
    again = C.build_story("PPLPHARMA")
    assert again["products"][0]["name"] == "Contract Drug Making (CDMO)"
    assert "changed" not in again["customers"]


def test_every_curated_entry_is_complete():
    themes = set(C._THEME_DEFAULTS)
    for sym, entry in C.CURATED.items():
        assert entry["visual_theme"] in themes, sym
        assert entry["simple_summary"] and entry["how_it_earns"], sym
        assert 2 <= len(entry["customers"]) <= 4, sym
        assert 3 <= len(entry["products"]) <= 4, sym
        for p in entry["products"]:
            assert p["name"] and p["desc"] and p["icon"], sym
