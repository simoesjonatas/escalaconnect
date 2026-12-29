"""Comunicados no app: para onde a pessoa pode mandar, enviar, os que mandou e abrir um comunicado.

As regras ficam em api/comunicados.py (líder → equipes que lidera; admin → todos ou só líderes).
"""
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import comunicados
from ..models import Comunicado
from .lideranca import Lider


class NovoComunicadoSerializer(serializers.Serializer):
    para = serializers.ChoiceField(choices=[p for p, _ in Comunicado.DESTINOS])
    equipe_id = serializers.IntegerField(required=False, allow_null=True)
    titulo = serializers.CharField(max_length=120)
    texto = serializers.CharField(max_length=Comunicado.TAMANHO_MAXIMO)


def _resumo(comunicado):
    return {
        'id': comunicado.pk,
        'titulo': comunicado.titulo,
        'texto': comunicado.texto,
        'para': comunicados.para_quem(comunicado),
        'remetente': comunicados.remetente(comunicado),
        'criado_em': comunicado.criado_em,
    }


def _numeros(comunicado):
    """Para quem mandou: quantos receberam, quantos abriram (no app ou no site) e quantos foram por e-mail.

    Quem recebeu por e-mail e abriu no site não conta nos abertos: o "de" é só de quem recebeu no app.
    """
    return comunicado.destinatarios.aggregate(
        pessoas=Count('pk'), lidos=Count('pk', filter=Q(lido_em__isnull=False, por_email=False)),
        por_email=Count('pk', filter=Q(por_email=True)))


class DestinosView(APIView):
    """Para onde a pessoa pode mandar, com quantos recebem e quantos no app (o resto vai por e-mail)."""
    permission_classes = [*APIView.permission_classes, Lider]

    def get(self, request):
        return Response({'destinos': comunicados.destinos(request.user),
                         'tamanho_maximo': Comunicado.TAMANHO_MAXIMO})


class ComunicadosView(APIView):
    """GET: os comunicados que a pessoa mandou. POST: envia um novo."""
    permission_classes = [*APIView.permission_classes, Lider]

    def get(self, request):
        enviados = (Comunicado.objects.filter(autor=request.user).select_related('autor', 'equipe')
                    .annotate(pessoas=Count('destinatarios'),
                              lidos=Count('destinatarios', filter=Q(destinatarios__lido_em__isnull=False,
                                                              destinatarios__por_email=False)),
                              por_email=Count('destinatarios', filter=Q(destinatarios__por_email=True)))[:50])
        return Response({'comunicados': [
            {**_resumo(c), 'pessoas': c.pessoas, 'lidos': c.lidos, 'por_email': c.por_email} for c in enviados]})

    def post(self, request):
        dados = NovoComunicadoSerializer(data=request.data)
        dados.is_valid(raise_exception=True)
        comunicado = comunicados.enviar(request.user, **dados.validated_data)
        return Response({**_resumo(comunicado), **_numeros(comunicado)}, status=201)


class ComunicadoView(APIView):
    """Um comunicado (para quem recebeu ou mandou). Abrir marca como lido."""

    def get(self, request, pk):
        comunicado = get_object_or_404(
            comunicados.visivel_para(request.user).select_related('autor', 'equipe'), pk=pk)
        meu = comunicado.autor_id == request.user.pk
        if not meu:
            comunicados.marcar_lido(comunicado, request.user)
        return Response({**_resumo(comunicado), 'meu': meu, **(_numeros(comunicado) if meu else {})})
