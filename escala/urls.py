from django.urls import path
from .views import *
from escala.desistencia_views import *
from escala.solicitacao_troca_views import *
from escala import chat_views, vagas_views

urlpatterns = [
    
    path('minhas-escalas/', minhas_escalas, name='minhas_escalas'),
    path('minhas-escalas/<int:pk>/', minha_escala_detail, name='minha_escala_detail'),
    path('minhas-escalas/<int:pk>/confirmar/', confirmar_minha_escala, name='confirmar_minha_escala'),
    path('minhas-escalas/agenda.ics', minha_agenda_ics, name='minha_agenda_ics'),
    path('vagas/', vagas_views.vagas_abertas, name='vagas_abertas'),
    path('vagas/<int:pk>/oferecer/', vagas_views.oferecer_para_vaga, name='oferecer_para_vaga'),
    path('vagas/<int:pk>/desistir/', vagas_views.desistir_da_vaga, name='desistir_da_vaga'),
    path('ofertas/<int:pk>/recusar/', vagas_views.recusar_oferta, name='recusar_oferta'),
    path('chat/<int:pk>/', chat_views.chat_do_culto, name='chat_do_culto'),
    path('chat/<int:pk>/mensagens/', chat_views.mensagens_do_chat, name='mensagens_do_chat'),
    path('chat/<int:pk>/enviar/', chat_views.enviar_no_chat, name='enviar_no_chat'),
    path('chat/<int:pk>/silenciar/', chat_views.silenciar_chat, name='silenciar_chat'),
    path('chat/<int:pk>/bloquear/', chat_views.bloquear_chat, name='bloquear_chat'),
    path('chat/mensagem/<int:pk>/apagar/', chat_views.apagar_do_chat, name='apagar_do_chat'),
    path('funcoes-eventos/', aplicar_funcoes_eventos, name='aplicar_funcoes_eventos'),

    
    path('<int:pk>/escalas/adicionar/', escala_create, name='escala_create'),
    path('<int:pk>/editar/', escala_update, name='escala_update'),
    path('<int:pk>/excluir/', escala_delete, name='escala_delete'),
    path('<int:pk>/', escala_detail, name='escala_detail'),
    path('<int:pk>/auto-escalar/', auto_escalar_evento, name='auto_escalar_evento'),
    
    path('escala/<int:escala_id>/escalar/<int:usuario_id>/', escalar_usuario, name='escalar_usuario'),
    path('escala/<int:escala_id>/escalar/<int:usuario_id>/equipe', escalar_usuario_equipe, name='escalar_usuario_equipe'),
    path('escala/<int:escala_id>/cancelar/', cancelar_escala, name='cancelar_escala'),
    path('escala/<int:escala_id>/cancelar/equipe', cancelar_escala_equipe, name='cancelar_escala_equipe'),
    
    path('desistencia/<int:escala_id>/', create_desistencia, name='sinalizar_impedimento'),
    path('desistencia/<int:escala_id>/cancelar/', cancelar_impedimento, name='cancelar_impedimento'),
    path('solicitacao-troca/<int:escala_id>/desistencia', solicitar_desistencia, name='solicitar_desistencia'),
    path('solicitacao-troca/detalhes-troca/<int:troca_id>/', detalhes_solicitacao_troca, name='detalhes_solicitacao_troca'),
    path('solicitacao-troca/<int:escala_id>/cancelar-troca', cancelar_solicitacao_troca, name='cancelar_solicitacao_troca'),
    path('solicitacao-troca/aprovar-troca/<int:troca_id>/', aprovar_solicitacao_troca, name='aprovar_solicitacao_troca'),
    path('solicitacao-troca/recusar-troca/<int:troca_id>/', recusar_solicitacao_troca, name='recusar_solicitacao_troca'),


    
    path('escala/<int:escala_id>/desistencia/', DetalhesDesistenciaPorEscalaView.as_view(), name='detalhes_desistencia_escala'),
    path('desistencia/aprovar/<int:desistencia_id>/', aprovar_desistencia, name='aprovar_desistencia'),
    path('desistencia/recusar/<int:desistencia_id>/', recusar_desistencia, name='recusar_desistencia'),




]
