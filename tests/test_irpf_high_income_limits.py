"""The IRPF preview must disclose tax rules it cannot calculate from portfolio data."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_irpf_preview_warns_about_monthly_dividend_withholding_limits():
    section = HTML[HTML.index('<h2>Antes de enviar</h2>'):HTML.index('</ul></div>', HTML.index('<h2>Antes de enviar</h2>'))]
    assert "R$ 50.000" in section
    assert "retenção de 10%" in section
    assert "valor total pago" in section
    assert "pagamentos por CNPJ/mês" in section
    assert "não calcula o IRRF" in section
    assert "Lei 15.270/2025" in section


def test_irpf_preview_warns_that_high_income_minimum_tax_is_not_calculated():
    section = HTML[HTML.index('<h2>Antes de enviar</h2>'):HTML.index('</ul></div>', HTML.index('<h2>Antes de enviar</h2>'))]
    assert "R$ 600.000" in section
    assert "não calcula esse imposto mínimo" in section
    assert "não reúne todas as fontes de renda" in section


def test_irpf_preview_warns_that_post_cutoff_purchase_date_does_not_prove_new_issue():
    section = HTML[HTML.index('<h2>Antes de enviar</h2>'):HTML.index('</ul></div>', HTML.index('<h2>Antes de enviar</h2>'))]
    assert "data da compra não comprova" in section
    assert "datas originais de emissão e integralização" in section
    assert "mercado secundário" in section
    assert "sem essa documentação, o saldo líquido fica sem estimativa" in section.lower()
