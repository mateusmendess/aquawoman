"""Pillow na pratica: o ImageField do Django depende dele para validar fotos."""
from io import BytesIO

import pytest
from django import forms
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image


def _png_pequeno():
    buffer = BytesIO()
    Image.new("RGB", (4, 4), color=(0, 120, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_imagefield_aceita_png_valido():
    arquivo = SimpleUploadedFile("foto-produto.png", _png_pequeno(), content_type="image/png")

    limpo = forms.ImageField().clean(arquivo)

    assert limpo.image.format == "PNG"
    assert limpo.image.size == (4, 4)


def test_imagefield_recusa_arquivo_que_nao_e_imagem():
    arquivo = SimpleUploadedFile("falso.png", b"isto nao e uma imagem", content_type="image/png")

    with pytest.raises(forms.ValidationError):
        forms.ImageField().clean(arquivo)
