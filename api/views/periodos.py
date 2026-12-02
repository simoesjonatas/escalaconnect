from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ..serializers.evento import EventoSerializer
from ..serializers.periodo import PeriodoSerializer, PorEventoSerializer


class PeriodosView(APIView):
    """Base das rotas de /disponibilidades/ e /indisponibilidades/.

    `periodos` é a instância de escalaconnect.periodos.Periodos, definida em
    api/urls.py: as regras são as mesmas para os dois lados.
    """
    periodos = None

    def get_periodo(self, pk):
        # Registro de outro usuário é 404.
        return get_object_or_404(self.periodos.do_usuario(self.request.user).select_related('evento'), pk=pk)

    def com_equipes(self, qs):
        return qs.prefetch_related('equipes') if self.periodos.por_equipe else qs


class PeriodoListView(PeriodosView):
    def get(self, request):
        qs = self.com_equipes(self.periodos.futuros(request.user).select_related('evento').order_by('data_inicio'))
        return Response(PeriodoSerializer(qs, many=True).data)

    def post(self, request):
        serializer = PeriodoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = dict(serializer.validated_data)
        equipes = self.periodos.equipes_escolhidas(request.user, dados.pop('equipe_ids', None))
        self.periodos.validar(request.user, dados['data_inicio'], dados['data_fim'])
        periodo = self.periodos.modelo.objects.create(usuario=request.user, **dados)
        self.periodos.definir_equipes(periodo, equipes)
        return Response(PeriodoSerializer(periodo).data, status=status.HTTP_201_CREATED)


class PeriodoDetailView(PeriodosView):
    def patch(self, request, pk):
        periodo = self.get_periodo(pk)
        serializer = PeriodoSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        dados = dict(serializer.validated_data)
        mudar_equipes = 'equipe_ids' in dados
        equipes = self.periodos.equipes_escolhidas(request.user, dados.pop('equipe_ids', None))
        for campo, valor in dados.items():
            setattr(periodo, campo, valor)
        self.periodos.validar(request.user, periodo.data_inicio, periodo.data_fim)
        periodo.save()
        if mudar_equipes:
            self.periodos.definir_equipes(periodo, equipes)
        return Response(PeriodoSerializer(periodo).data)

    def delete(self, request, pk):
        self.get_periodo(pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PeriodoEventosView(PeriodosView):
    """Eventos dos próximos 60 dias em que o usuário ainda não registrou este tipo de período."""

    def get(self, request):
        eventos = self.periodos.eventos_elegiveis(request.user).select_related('equipe')
        return Response(EventoSerializer(eventos, many=True).data)


class PeriodoPorEventoView(PeriodosView):
    """Registra um período para cada evento escolhido."""

    def post(self, request):
        serializer = PorEventoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = serializer.validated_data
        criados = self.periodos.registrar_por_eventos(request.user, dados['evento_ids'], dados.get('equipe_ids'))
        return Response({'criados': criados})
