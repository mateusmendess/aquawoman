"""Pix "copia e cola" montado pelo site (pedido R3a). Todas as chaves aqui são falsas."""
from decimal import Decimal

import pytest

from apps.pedidos.pix import crc16, payload_pix, pix_configurado, qr_svg

DADOS = {
    "chave": "chave-falsa-de-teste",
    "nome": "Loja de Teste",
    "cidade": "Cidade Teste",
    "valor": Decimal("169.55"),
    "identificador": "PEDIDO128",
}


def _ler(codigo):
    """Desmonta o código em [(id, valor)], conferindo que os tamanhos batem até o fim."""
    campos = []
    while codigo:
        tamanho = int(codigo[2:4])
        valor = codigo[4:4 + tamanho]
        assert len(valor) == tamanho
        campos.append((codigo[:2], valor))
        codigo = codigo[4 + tamanho:]
    return campos


def _campo(numero, **extra):
    return dict(_ler(payload_pix(**{**DADOS, **extra})))[numero]


def test_crc16_do_vetor_de_referencia():
    assert crc16("123456789") == "29B1"


def test_payload_campo_a_campo():
    codigo = payload_pix(**DADOS)
    assert _ler(codigo) == [
        ("00", "01"),
        ("26", "0014br.gov.bcb.pix0120chave-falsa-de-teste"),
        ("52", "0000"),
        ("53", "986"),
        ("54", "169.55"),
        ("58", "BR"),
        ("59", "LOJA DE TESTE"),
        ("60", "CIDADE TESTE"),
        ("62", "0509PEDIDO128"),
        ("63", codigo[-4:]),
    ]


def test_crc_final_confere_ao_recalcular():
    codigo = payload_pix(**DADOS)
    assert codigo[-8:-4] == "6304"
    assert crc16(codigo[:-4]) == codigo[-4:]


@pytest.mark.parametrize("valor, escrito", [
    (Decimal("169.55"), "169.55"), (Decimal("7"), "7.00"), (Decimal("1234.5"), "1234.50"), (Decimal("0.01"), "0.01"),
])
def test_valor_com_ponto_e_duas_casas(valor, escrito):
    assert _campo("54", valor=valor) == escrito


@pytest.mark.parametrize("valor", [Decimal("0"), Decimal("-1.00"), Decimal("0.001")])
def test_valor_zero_ou_negativo_e_erro(valor):
    with pytest.raises(ValueError):
        payload_pix(**{**DADOS, "valor": valor})


def test_nome_e_cidade_saem_sem_acento_em_maiusculas_e_cortados():
    assert _campo("59", nome="  Comércio de Ação & Limpeza Geral Ltda") == "COMERCIO DE ACAO LIMPEZA"
    assert _campo("60", cidade="São João do Araguaia") == "SAO JOAO DO ARA"


def test_identificador_fica_so_com_letras_e_numeros():
    assert _campo("62", identificador="PEDIDO #12-8/ção") == "0510PEDIDO128o"
    assert _campo("62", identificador="A" * 40) == "0525" + "A" * 25


@pytest.mark.parametrize("extra", [{"chave": " "}, {"chave": "x" * 78}, {"nome": "!!!"}, {"cidade": ""}])
def test_dado_que_falta_ou_nao_cabe_e_erro(extra):
    with pytest.raises(ValueError):
        payload_pix(**{**DADOS, **extra})


@pytest.mark.parametrize("falta", ["chave", "nome", "cidade"])
def test_sem_um_dos_tres_dados_o_pix_fica_desligado(settings, pix_ligado, falta):
    assert pix_configurado() is True
    settings.LOJA = {**settings.LOJA, "pix": {**settings.LOJA["pix"], falta: ""}}
    assert pix_configurado() is False


def test_qr_e_svg_embutido_sem_style_nem_arquivo_externo():
    svg = qr_svg(payload_pix(**DADOS))
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    for proibido in ("style=", "data:", "http", "<image", "<script"):
        assert proibido not in svg
