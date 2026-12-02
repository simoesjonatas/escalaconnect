from rest_framework.response import Response
from rest_framework.views import APIView

from .. import novidades


def _dados(novidade, ultima_vista):
    return {
        'id': novidade.pk,
        'titulo': novidade.titulo,
        'texto': novidade.texto,
        'data': novidade.data.isoformat(),
        'so_lideres': novidade.publico == novidade.PUBLICO_LIDERES,
        'nova': novidade.pk > ultima_vista,
    }


class NovidadesView(APIView):
    """O que mudou no app e no site, da mais nova para a mais antiga; `nova` = ainda não vista."""

    def get(self, request):
        ultima = novidades.ultima_vista(request.user)
        lista = list(novidades.novidades_para(request.user))
        return Response({
            'novidades': [_dados(n, ultima) for n in lista],
            'nao_vistas': sum(n.pk > ultima for n in lista),
        })


class NovidadesVistasView(APIView):
    """A pessoa abriu as novidades (ou fechou o cartão do Início): tudo passa a contar como visto."""

    def post(self, request):
        novidades.marcar_vistas(request.user)
        return Response({'nao_vistas': 0})


def resumo_para_o_inicio(usuario):
    """Para o cartão "O que há de novo" do Início: a mais nova ainda não vista e quantas são."""
    nao_vistas = novidades.nao_vistas(usuario)
    mais_nova = nao_vistas.first()
    return {
        'novidades_nao_vistas': nao_vistas.count(),
        'novidade': {'id': mais_nova.pk, 'titulo': mais_nova.titulo, 'data': mais_nova.data.isoformat()}
        if mais_nova else None,
    }
