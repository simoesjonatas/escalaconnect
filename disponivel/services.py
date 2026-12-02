from django.contrib.auth import get_user_model
from django.db.models import Count

from escalaconnect.periodos import Periodos
from ocupado.models import Ocupado

from .models import Disponivel

disponibilidades = Periodos(
    Disponivel, Ocupado,
    "Existe uma indisponibilidade registrada que conflita com este período de disponibilidade.",
    exige_equipe=True,
    por_equipe=True,
)


def _membros(equipe):
    return (
        get_user_model().objects
        .filter(is_active=True, membrosequipe__equipe=equipe, membrosequipe__aprovado=True)
        .distinct()
        .order_by('first_name', 'username')
    )


def _com_disponibilidade(ano, mes):
    from escalaconnect.tasks_availability import _month_bounds

    inicio, fim, _, _ = _month_bounds(ano, mes)
    return Disponivel.objects.filter(data_inicio__lte=fim, data_fim__gte=inicio)


def _ofertas(equipe, ano, mes):
    """Ofertas "Quer servir" ainda abertas em vagas da equipe, em cultos do mês."""
    from escala.services import ofertas_pendentes
    from escalaconnect.tasks_availability import _month_bounds

    inicio, fim, _, _ = _month_bounds(ano, mes)
    return ofertas_pendentes().filter(
        escala__funcao__equipe=equipe, escala__evento__data_inicio__gte=inicio, escala__evento__data_inicio__lte=fim)


def _escalas(equipe, ano, mes):
    """Escalas de alguém em funções da equipe, em cultos do mês (vaga aberta não entra)."""
    from escala.models import Escala
    from escalaconnect.tasks_availability import _month_bounds

    inicio, fim, _, _ = _month_bounds(ano, mes)
    return Escala.objects.filter(
        usuario__isnull=False, funcao__equipe=equipe, evento__data_inicio__gte=inicio, evento__data_inicio__lte=fim)


def ids_que_nao_precisam_de_pedido(equipe, ano, mes):
    """Quem não recebe o pedido de disponibilidade da equipe no mês: já marcou alguma disponibilidade,
    já quer servir numa vaga da equipe ou já está escalado nela."""
    ids = set(_com_disponibilidade(ano, mes).values_list('usuario_id', flat=True))
    ids.update(_ofertas(equipe, ano, mes).values_list('candidato_id', flat=True))
    ids.update(_escalas(equipe, ano, mes).values_list('usuario_id', flat=True))
    return ids


def disponibilidade_da_equipe(equipe, ano, mes):
    """Os membros aprovados da equipe no mês, cada um numa lista só:

    - marcaram: disponibilidade que vale para a equipe (`marcados` datas; `ofertas` se também quer servir);
    - querem_servir: sem disponibilidade para ela, mas se ofereceram em vagas dela (`ofertas`);
    - escalados: só estão escalados nela (`escalas`);
    - so_outras_equipes: marcaram, mas só para outras equipes;
    - faltantes: nada disso (são os que recebem o pedido).
    """
    no_mes = _com_disponibilidade(ano, mes)
    marcados = dict(no_mes.para_equipe(equipe).order_by().values('usuario_id').annotate(n=Count('pk'))
                    .values_list('usuario_id', 'n'))
    ofertas = dict(_ofertas(equipe, ano, mes).order_by().values('candidato_id')
                   .annotate(n=Count('escala_id', distinct=True)).values_list('candidato_id', 'n'))
    escalas = dict(_escalas(equipe, ano, mes).order_by().values('usuario_id').annotate(n=Count('pk'))
                   .values_list('usuario_id', 'n'))
    com_alguma = set(no_mes.values_list('usuario_id', flat=True))

    listas = {'marcaram': [], 'querem_servir': [], 'escalados': [], 'so_outras_equipes': [], 'faltantes': []}
    for pessoa in _membros(equipe):
        pessoa.marcados = marcados.get(pessoa.pk, 0)
        pessoa.ofertas = ofertas.get(pessoa.pk, 0)
        pessoa.escalas = escalas.get(pessoa.pk, 0)
        if pessoa.marcados:
            lista = 'marcaram'
        elif pessoa.ofertas:
            lista = 'querem_servir'
        elif pessoa.escalas:
            lista = 'escalados'
        elif pessoa.pk in com_alguma:
            lista = 'so_outras_equipes'
        else:
            lista = 'faltantes'
        listas[lista].append(pessoa)
    return listas
