import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]


def test_home_responde_200(client):
    assert client.get("/").status_code == 200


def test_lista_de_produtos_responde_200(client):
    assert client.get("/produtos/").status_code == 200


def test_painel_redireciona_anonimo(client):
    resposta = client.get("/painel/")
    assert resposta.status_code == 302
    assert "/admin/login/" in resposta["Location"]


def test_minha_conta_redireciona_anonimo(client):
    resposta = client.get("/minha-conta/")
    assert resposta.status_code == 302
    assert "/login/" in resposta["Location"]
