from app.market_overview import parse_investidor10_asset_classifications


def test_public_investidor10_stock_classification_parser_extracts_sector_and_segment():
    page = """
      <section>
        <p>Liquidez Média Diária</p>
        <p>Setor</p><p>Consumo Cíclico</p>
        <p>Segmento</p><p>Incorporações</p>
        <h2>Regiões onde JHSF gera receita</h2>
      </section>
    """
    assert parse_investidor10_asset_classifications(page, "acao") == {
        "setor": "Consumo Cíclico",
        "segmento": "Incorporações",
    }


def test_public_investidor10_fii_classification_parser_extracts_segment_and_fund_type():
    page = """
      <section>
        <h2>Informações sobre HGLG11</h2>
        <p>Segmento</p><p>Logístico / Indústria / Galpões</p>
        <p>Tipo de Fundo</p><p>Fundo de Tijolo</p>
        <p>Prazo de duração</p><p>Indeterminado</p>
      </section>
    """
    assert parse_investidor10_asset_classifications(page, "fii") == {
        "segmento": "Logístico / Indústria / Galpões",
        "tipo_fii": "Fundo de Tijolo",
    }
