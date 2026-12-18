from django.urls import path
from . import views

app_name = 'produtos'

urlpatterns = [
    path('', views.home, name='home'),
    path('produtos/', views.lista_produtos, name='lista'),
    # "sugestoes/" vem antes de <slug>: senão a página de um produto com esse slug esconderia a rota.
    path('produtos/sugestoes/', views.sugestoes, name='sugestoes'),
    path('produtos/<slug:slug>/', views.detalhe, name='detalhe'),
]
