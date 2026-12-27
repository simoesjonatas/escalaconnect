from datetime import datetime, time, timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from escala.models import Escala
from evento.models import Evento
from evento.services import feed_calendario

from ..serializers.evento import EditarEventoSerializer, EventoSerializer, JanelaCalendarioSerializer


def _inicio_do_dia(data):
    return timezone.make_aware(datetime.combine(data, time.min))


class EventoListView(APIView):
    """Calendário: eventos visíveis ao usuário na janela, com as escalas dele em cada um."""

    def get(self, request):
        params = JanelaCalendarioSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        dados = params.validated_data
        hoje = timezone.localdate()
        inicio = dados.get('inicio') or hoje - timedelta(days=30)
        fim = dados.get('fim') or hoje + timedelta(days=120)

        eventos = feed_calendario(
            request.user,
            filtro=dados.get('filtro', ''),
            equipe=dados.get('equipe', ''),
            inicio=_inicio_do_dia(inicio),
            fim=_inicio_do_dia(fim + timedelta(days=1)),
        )
        return Response([
            {
                **EventoSerializer(evento).data,
                'escalado': bool(minha),
                'confirmada': bool(minha and minha['confirmada']),
                'funcoes': minha['funcoes'] if minha else [],
            }
            for evento, minha in eventos
        ])


class EscalaDoEventoView(APIView):
    """Quem está (ou esteve) escalado num evento, por equipe. Vale para quem enxerga o evento no calendário."""

    def get(self, request, pk):
        evento = get_object_or_404(Evento.objects.visiveis_para(request.user).select_related('equipe'), pk=pk)
        escalas = (
            Escala.objects.filter(evento=evento)
            .select_related('funcao__equipe', 'usuario')
            .order_by('funcao__equipe__nome', 'funcao__nome', 'pk')
        )
        equipes = {}
        for e in escalas:
            equipe = e.funcao.equipe.nome if e.funcao and e.funcao.equipe else 'Sem equipe'
            equipes.setdefault(equipe, []).append({
                'funcao': e.funcao.nome if e.funcao else '',
                'nome': (e.usuario.get_full_name() or e.usuario.username) if e.usuario else None,
                'confirmada': e.confirmada,
                'eu': e.usuario_id == request.user.pk,
            })
        return Response({
            'evento': EventoSerializer(evento).data,
            'passado': evento.data_fim < timezone.now(),
            'pode_editar': evento.pode_ser_gerenciada_por(request.user),
            # Pessoas antes das vagas em cada equipe.
            'equipes': [
                {'equipe': nome, 'pessoas': sorted(pessoas, key=lambda p: p['nome'] is None)}
                for nome, pessoas in equipes.items()
            ],
        })


class EventoView(APIView):
    """Editar (nome, início e fim) ou excluir um evento pelo app. Mesma regra do site
    (Evento.pode_ser_gerenciada_por): o admin mexe em qualquer evento; o líder, nos eventos da equipe dele."""

    def get_evento(self, pk):
        evento = get_object_or_404(Evento.objects.visiveis_para(self.request.user).select_related('equipe'), pk=pk)
        if not evento.pode_ser_gerenciada_por(self.request.user):
            raise PermissionDenied('Só a administração ou a liderança da equipe do evento pode alterá-lo.')
        return evento

    def get(self, request, pk):
        evento = self.get_evento(pk)
        escalas = Escala.objects.filter(evento=evento)
        return Response({
            **EventoSerializer(evento).data,
            # Para avisar, antes de excluir, o que vai junto.
            'funcoes': escalas.count(),
            'escalados': escalas.filter(usuario__isnull=False).count(),
        })

    def patch(self, request, pk):
        evento = self.get_evento(pk)
        dados = EditarEventoSerializer(data=request.data)
        dados.is_valid(raise_exception=True)
        dados = dados.validated_data
        if 'nome' in dados and not dados['nome']:
            raise ValidationError({'nome': 'Dê um nome ao evento.'})
        inicio, fim = dados.get('data_inicio', evento.data_inicio), dados.get('data_fim', evento.data_fim)
        if fim <= inicio:
            raise ValidationError({'data_fim': 'O fim precisa ser depois do início.'})
        evento.nome = dados.get('nome', evento.nome)
        evento.data_inicio, evento.data_fim = inicio, fim
        evento.save(update_fields=['nome', 'data_inicio', 'data_fim'])
        return Response(EventoSerializer(evento).data)

    def delete(self, request, pk):
        """Exclui o evento com as escalas, as disponibilidades e o chat dele (como no site)."""
        self.get_evento(pk).delete()
        return Response(status=204)
