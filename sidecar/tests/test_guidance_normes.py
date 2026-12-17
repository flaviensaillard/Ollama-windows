"""Bible des normes : section normes chargée + marqueurs clés présents."""
from sw_agent.tools.guidance import sections, _file_section


def test_section_normes_disponible():
    assert "normes" in sections()


def test_bible_contient_les_normes_verifiees():
    text = _file_section("normes")
    assert text and len(text) > 8000, "bible trop courte"
    for marker in (
        "ISO 2768-1",
        "±0,8",
        "ISO 22081:2021",
        "ISO 129-1",
        "ISO 6410-1",
        "ISO 21920-1",
        "ISO 13444",
        "ISO 5457",
        "1,25",
        "jamais inventer",
        "Pliage",              # §14 : infos minimales par procédé
        "jet d'eau",
        "rayon d'angle",
    ):
        assert marker in text, f"marqueur absent: {marker}"
    # hors périmètre validé : ni soudage, ni ASME
    assert "ISO 2553" not in text
    assert "ASME" not in text
