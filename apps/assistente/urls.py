from django.urls import path

from . import views

urlpatterns = [
    path('perguntar/', views.PerguntarView.as_view(), name='perguntar'),
    path('limpar/', views.LimparConversaView.as_view(), name='limpar'),
]
