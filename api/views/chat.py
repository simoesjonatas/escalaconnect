"""Chat do culto no app: as conversas de um culto, as mensagens de cada uma, silenciar, apagar e
bloquear (admin).

As regras ficam em escala/chat.py. A conversa do culto inteiro vem sem `equipe`; a de uma equipe,
com `equipe=<id>` (na query do GET ou no corpo do POST).
"""
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from equipe.models import Equipe
from escala import chat
from escala.models import MensagemDoCulto
from evento.models import Evento

from ..serializers.evento import EventoSerializer


class NovaMensagemSerializer(serializers.Serializer):
    equipe = serializers.IntegerField(required=False, allow_null=True)
    texto = serializers.CharField(max_length=chat.TAMANHO_MAXIMO, trim_whitespace=True)
    mencoes = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=50)
    resposta_a = serializers.IntegerField(required=False, allow_null=True)


class BloquearSerializer(serializers.Serializer):
    bloqueado = serializers.BooleanField()


class SilenciarSerializer(serializers.Serializer):
    equipe = serializers.IntegerField(required=False, allow_null=True)
    silenciada = serializers.BooleanField()


def _citacao(original):
    """A mensagem respondida, citada em cima da resposta (vazia se foi apagada)."""
    if original is None:
        return None
    return {'id': original.pk, 'texto': original.texto[:300],
            'autor': {'id': original.autor_id, 'nome': original.autor.get_full_name() or original.autor.username}}


def _mensagem(mensagem, usuario, rotulos, pode_moderar):
    minha = mensagem.autor_id == usuario.pk
    return {
        'id': mensagem.pk,
        'texto': mensagem.texto,
        'criada_em': mensagem.criada_em,
        'autor': {'id': mensagem.autor_id, 'nome': mensagem.autor.get_full_name() or mensagem.autor.username},
        'rotulo': rotulos.get(mensagem.autor_id, ''),
        'mencoes': [{'id': u.pk, 'nome': u.get_full_name() or u.username} for u in mensagem.mencionados.all()],
        'resposta_a': _citacao(mensagem.resposta_a),
        'minha': minha,
        'pode_apagar': minha or pode_moderar,
    }


class ChatView(APIView):
    def get_evento(self, pk):
        return get_object_or_404(Evento, pk=pk)

    def get_equipe(self, evento, equipe_id):
        """A equipe da conversa (None = o culto inteiro); 404 para quem não participa dela."""
        equipe = None
        if equipe_id not in (None, ''):
            try:
                equipe = Equipe.objects.filter(pk=int(equipe_id)).first()
            except (TypeError, ValueError):
                equipe = None
            if equipe is None:
                raise NotFound('Conversa não encontrada.')
        if not chat.pode_ver(self.request.user, evento, equipe):
            raise NotFound('Conversa não encontrada.')
        return equipe


class ConversasView(ChatView):
    def get(self, request, pk):
        """As conversas do culto para a pessoa: a do culto inteiro e as das equipes dela."""
        evento = self.get_evento(pk)
        conversas = chat.conversas(request.user, evento)
        if not conversas:
            raise NotFound('Você não serve neste culto.')
        return Response({
            'evento': EventoSerializer(evento).data,
            'aberta': chat.aberta(evento),
            'bloqueado': evento.chat_bloqueado,
            'pode_bloquear': chat.pode_bloquear(request.user),
            'apaga_em': chat.apaga_em(evento),
            'conversas': [chat.resumo(request.user, evento, equipe) for equipe in conversas],
        })


class MensagensView(ChatView):
    def get(self, request, pk):
        """As mensagens mais recentes da conversa; ao abrir, ficam lidas."""
        evento = self.get_evento(pk)
        equipe = self.get_equipe(evento, request.query_params.get('equipe'))
        lista = chat.ler(request.user, evento, equipe)
        rotulos = chat.rotulos(evento, equipe, {m.autor_id for m in lista})
        pode_moderar = chat.moderador(request.user, evento, equipe)
        return Response({
            'aberta': chat.aberta(evento),
            'bloqueado': evento.chat_bloqueado,
            'silenciada': chat.resumo(request.user, evento, equipe)['silenciada'],
            'mensagens': [_mensagem(m, request.user, rotulos, pode_moderar) for m in lista],
            # Para marcar com @.
            'pessoas': chat.pessoas_para_mencionar(request.user, evento, equipe),
        })

    def post(self, request, pk):
        evento = self.get_evento(pk)
        dados = NovaMensagemSerializer(data=request.data)
        dados.is_valid(raise_exception=True)
        equipe = self.get_equipe(evento, dados.validated_data.get('equipe'))
        mensagem = chat.enviar(request.user, evento, equipe, dados.validated_data['texto'],
                               dados.validated_data.get('mencoes', ()), dados.validated_data.get('resposta_a'))
        rotulos = chat.rotulos(evento, equipe, {request.user.pk})
        return Response(_mensagem(mensagem, request.user, rotulos, False), status=201)


class SilenciarView(ChatView):
    def post(self, request, pk):
        """Liga ou desliga os avisos de uma conversa só para quem pediu."""
        evento = self.get_evento(pk)
        dados = SilenciarSerializer(data=request.data)
        dados.is_valid(raise_exception=True)
        equipe = self.get_equipe(evento, dados.validated_data.get('equipe'))
        chat.silenciar(request.user, evento, equipe, dados.validated_data['silenciada'])
        return Response(chat.resumo(request.user, evento, equipe))


class BloquearView(ChatView):
    def post(self, request, pk):
        """Admin: bloqueia (só leitura para todos) ou desbloqueia o chat do culto inteiro."""
        evento = self.get_evento(pk)
        dados = BloquearSerializer(data=request.data)
        dados.is_valid(raise_exception=True)
        chat.bloquear(request.user, evento, dados.validated_data['bloqueado'])
        return Response({'bloqueado': evento.chat_bloqueado})


class MensagemView(ChatView):
    def delete(self, request, pk):
        mensagem = get_object_or_404(MensagemDoCulto.objects.select_related('evento', 'equipe'), pk=pk)
        if not chat.pode_ver(request.user, mensagem.evento, mensagem.equipe):
            raise NotFound('Mensagem não encontrada.')
        chat.apagar(request.user, mensagem)
        return Response(status=204)
