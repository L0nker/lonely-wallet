from pathlib import Path


def test_my_proventos_table_has_same_mobile_inset_as_its_filters():
    source = Path("app/templates/index.html").read_text(encoding="utf-8")
    section_start = source.index('<h2>Meus proventos</h2>')
    section_end = source.index('</section>', section_start)
    section = source[section_start:section_end]

    assert '<div class="tablewrap my-provents-tablewrap">' in section
    assert 'class="toolbar my-provents-toolbar"' in section
    assert '<div class="tablewrap my-provents-tablewrap">' not in source[:section_start]


def test_my_proventos_table_inset_is_mobile_only_and_keeps_horizontal_scroll():
    source = Path("app/templates/index.html").read_text(encoding="utf-8")
    marker = "/* Alinha a tabela de Meus proventos aos filtros no mobile"
    marker_start = source.index(marker)
    css = source[marker_start:source.index("</style>", marker_start)]

    assert "@media(max-width:760px)" in css
    assert ".panel > .my-provents-tablewrap" in css
    assert "width:100%!important" in css
    assert "margin-left:0!important" in css
    assert "margin-right:0!important" in css
    assert ".tablewrap:has(> table), .tablewrap:has(table.data)" in source
    assert "overflow-x: auto !important" in source
