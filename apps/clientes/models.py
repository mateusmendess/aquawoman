from django.db import models

class Cliente(models.Model):
    nome = models.CharField(max_length=200)
    email = models.EmailField(unique=True)
    telefone = models.CharField(max_length=20, blank=True)
    endereco = models.TextField(blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    senha_hash = models.CharField(max_length=255)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'

    def __str__(self):
        return f'{self.nome} ({self.email})'


class TentativaLogin(models.Model):
    """Uma falha de login, na loja ou no /admin/. Apagada depois de 1 dia (ver limite.py)."""
    LOJA = 'loja'
    ADMIN = 'admin'

    email = models.CharField(max_length=254)  # normalizado; no admin, o usuário digitado
    ip = models.GenericIPAddressField(null=True, blank=True)
    quando = models.DateTimeField(db_index=True)
    origem = models.CharField(max_length=5, choices=[(LOJA, 'Loja'), (ADMIN, 'Admin')])

    class Meta:
        verbose_name = 'Tentativa de login'
        verbose_name_plural = 'Tentativas de login'
        indexes = [
            models.Index(fields=['origem', 'email', 'quando'], name='tentativa_email_idx'),
            models.Index(fields=['ip', 'quando'], name='tentativa_ip_idx'),
        ]
