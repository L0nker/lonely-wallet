from pathlib import Path


def test_my_proventos_table_has_same_mobile_inset_as_its_filters():
    source = Path("app/templates/index.html").read_text(encoding="utf-8")
    section_start = source.index('<h2>Meus proventos</h2>')
    section_end = source.index('</section>', section_start)
    section = source[section_start:section_end]

    assert '<div class="tablewrap prov-monthly-tablewrap">' in section
    assert '<div class="tablewrap my-provents-tablewrap">' in section
    assert 'class="toolbar my-provents-toolbar"' in section
    assert 'id="provMonthlyHistoryPagination"' in section


def test_my_proventos_table_exception_overrides_global_mobile_bleed():
    source = Path("app/templates/index.html").read_text(encoding="utf-8")
    global_rule = source.index(".panel > .tablewrap{")
    exception = source.index("#page-proventos .panel.section > :is(.prov-monthly-tablewrap,.my-provents-tablewrap)")
    assert exception > global_rule
    assert "@media(max-width:760px)" in source[exception - 40:exception]
    assert "width:100%!important" in source[exception:exception + 500]
    assert "margin-left:0!important" in source[exception:exception + 500]
    assert "margin-right:0!important" in source[exception:exception + 500]
    assert "overflow-x:auto!important" in source[exception:exception + 600]


def test_final_mobile_table_css_has_balanced_style_boundaries():
    source = Path("app/templates/index.html").read_text(encoding="utf-8")
    marker = "/* Tabelas de cards comuns ocupam toda a largura interna"
    start = source.index(marker)
    end = source.index("</style>", start)
    block = source[start:end]
    assert "margin-right:-\n/*" not in block
    assert block.rstrip().endswith("}")
