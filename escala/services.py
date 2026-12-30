"""Regras das escalas do voluntário, compartilhadas entre o site e a API do app."""
from datetime import timedelta

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from equipe.models import Equipe, MembrosEquipe
from escalaconnect import mensagens_push
from escalaconnect.push import notificar_push
from escalaconnect.regras import RegraDeNegocio
from evento.models import Notification

from .models import Desistencia, Escala, Rendimento, SolicitacaoTroca

DIAS_DE_VAGAS = 60


def escalas_futuras(usuario):
    """Escalas do usuário em eventos que começam de hoje em diante."""
    return Escala.objects.filter(
        usuario=usuario,
        # "Hoje" no fuso local: com a data em UTC, depois das 21h os eventos
        # do próprio dia sumiam da lista.
        evento__data_inicio__date__gte=timezone.localdate(),
    )


def _avisar_saida_da_escala(usuario_id, escala, mensagem, purpose):
    notificar_push(
        usuario_id, *mensagem(escala),
        tipo='saiu_da_escala', purpose=purpose, escala_id=escala.pk,
    )


def _avisar_pedido_recusado(usuario_id, escala):
    # A pessoa continua escalada: o toque abre a escala, como no aviso de escalado.
    notificar_push(
        usuario_id, *mensagens_push.pedido_recusado(escala),
        tipo='pedido_recusado', purpose=Notification.PURPOSE_REQUEST_DECLINED, escala_id=escala.pk,
    )


def _exigir_dono(escala, usuario, mensagem):
    if escala.usuario_id != usuario.pk:
        raise RegraDeNegocio(mensagem, code='escala_de_outro_usuario')


# ── Confirmação ──

def validar_confirmacao(escala, usuario):
    _exigir_dono(escala, usuario, "Você só pode confirmar sua própria escala.")
    if escala.evento.data_fim < timezone.now():
        raise RegraDeNegocio(
            "Você não pode confirmar uma escala de um evento já encerrado.", code='evento_encerrado')
    if escala.confirmada:
        raise RegraDeNegocio("Esta escala já foi confirmada anteriormente.", code='ja_confirmada')


def confirmar_escala(escala, usuario):
    validar_confirmacao(escala, usuario)
    escala.confirmada = True
    escala.data_confirmacao = timezone.now()
    escala.save()
    return escala


# ── Impedimento (desistência com motivo) ──

def validar_impedimento(escala, usuario):
    _exigir_dono(escala, usuario, "Você só pode sinalizar impedimento na sua própria escala.")
    if escala.evento.data_inicio <= timezone.now():
        raise RegraDeNegocio(
            "Não é possível sinalizar desistência após o início do evento.", code='evento_iniciado')
    if Desistencia.objects.filter(escala=escala, usuario=usuario, aprovada=False).exists():
        raise RegraDeNegocio("Você já sinalizou desistência para esta escala.", code='ja_sinalizado')
    # Um pedido por vez: o líder não precisa avaliar impedimento e troca da mesma escala.
    if SolicitacaoTroca.objects.filter(escala_origem=escala, aprovada=False).exists():
        raise RegraDeNegocio(
            "Você já pediu troca desta escala. Cancele o pedido de troca para sinalizar impedimento.",
            code='troca_pendente')


def sinalizar_impedimento(escala, usuario, motivo):
    validar_impedimento(escala, usuario)
    return Desistencia.objects.create(escala=escala, usuario=usuario, motivo=motivo)


def cancelar_impedimento(escala, usuario):
    """O voluntário desiste do impedimento ainda em análise e continua escalado."""
    _exigir_dono(escala, usuario, "Você só pode cancelar o impedimento da sua própria escala.")
    apagados, _ = Desistencia.objects.filter(escala=escala, aprovada=False).delete()
    if not apagados:
        raise RegraDeNegocio("Nenhum impedimento em análise encontrado.", code='sem_impedimento')


def aprovar_desistencia(desistencia):
    """Aprova a desistência e libera a vaga. Devolve False se já estava aprovada."""
    if desistencia.aprovada:
        return False
    desistencia.aprovada = True
    desistencia.data_aprovacao = timezone.now()
    desistencia.save()
    desistencia.escala.clear_escala()
    _avisar_saida_da_escala(
        desistencia.usuario_id, desistencia.escala, mensagens_push.impedimento_aceito,
        Notification.PURPOSE_WITHDRAWAL_APPROVED)
    return True


def recusar_desistencia(desistencia):
    """Descarta o impedimento: a pessoa continua escalada e é avisada."""
    if desistencia.aprovada:
        raise RegraDeNegocio("Este impedimento já foi aprovado.", code='ja_aprovado')
    escala = desistencia.escala
    desistencia.delete()
    _avisar_pedido_recusado(desistencia.usuario_id, escala)


# ── Solicitação de troca ──

def validar_solicitacao_troca(escala, usuario):
    _exigir_dono(escala, usuario, "Você só pode pedir troca da sua própria escala.")
    if SolicitacaoTroca.objects.filter(solicitante=usuario, escala_origem=escala, aprovada=False).exists():
        raise RegraDeNegocio(
            'Você já possui uma solicitação pendente para esta escala.', code='solicitacao_pendente')
    if Desistencia.objects.filter(escala=escala, aprovada=False).exists():
        raise RegraDeNegocio(
            "Você já sinalizou impedimento nesta escala. Cancele o impedimento para pedir troca.",
            code='impedimento_pendente')


def solicitar_troca(escala, usuario):
    validar_solicitacao_troca(escala, usuario)
    return SolicitacaoTroca.objects.create(
        escala_origem=escala,
        solicitante=usuario,
        tipo_solicitacao='desistencia',
        data_solicitacao=timezone.now(),
    )


def cancelar_troca(escala, usuario):
    _exigir_dono(escala, usuario, "Você só pode cancelar a solicitação da sua própria escala.")
    solicitacao = SolicitacaoTroca.objects.filter(escala_origem=escala, aprovada=False).first()
    if solicitacao is None:
        raise RegraDeNegocio("Nenhuma solicitação pendente encontrada.", code='sem_solicitacao')
    solicitacao.delete()


def aprovar_troca(troca, lider):
    """Aprova a troca e libera a vaga. Devolve False se já estava aprovada."""
    if troca.aprovada:
        # Não limpa a escala de novo: a vaga pode já ter sido repassada a outro voluntário.
        return False
    troca.lider_aprovador = lider
    troca.aprovada = True
    troca.data_aprovacao = timezone.now()
    troca.save()
    troca.escala_origem.clear_escala()
    _avisar_saida_da_escala(
        troca.solicitante_id, troca.escala_origem, mensagens_push.troca_aprovada, Notification.PURPOSE_SWAP_APPROVED)
    return True


def recusar_troca(troca):
    """Descarta o pedido de troca: a pessoa continua escalada e é avisada."""
    if troca.aprovada:
        raise RegraDeNegocio("Esta troca já foi aprovada.", code='ja_aprovada')
    escala = troca.escala_origem
    troca.delete()
    _avisar_pedido_recusado(troca.solicitante_id, escala)


# ── Vagas (líder) ──

def onde_serve_no_evento(pares):
    """{(evento_id, usuario_id): "Função · Equipe"} de quem já está escalado nesses eventos.

    `pares` são (evento_id, usuario_id); quem serve em mais de uma função aparece com todas.
    """
    pares = set(pares)
    if not pares:
        return {}
    escalas = (
        Escala.objects
        .filter(evento_id__in={e for e, _ in pares}, usuario_id__in={u for _, u in pares})
        .select_related('funcao__equipe').order_by('funcao__nome')
    )
    funcoes = {}
    for e in escalas:
        if (e.evento_id, e.usuario_id) in pares:
            funcoes.setdefault((e.evento_id, e.usuario_id), []).append(f'{e.funcao.nome} · {e.funcao.equipe.nome}')
    return {chave: ', '.join(nomes) for chave, nomes in funcoes.items()}


def escalar_em_vaga(escala, usuario, mesmo_evento=False):
    """Coloca um membro aprovado da equipe numa vaga em aberto de evento que ainda não terminou.

    Evento já começado ainda aceita: o líder completa a escala durante o culto (ou num evento
    longo, como a COPY DIÁRIA das 12h às 22h), como mostra a tela do culto.

    Quem já serve em outra função do mesmo evento só entra com `mesmo_evento` (o líder viu o
    aviso e confirmou, como no site). O aviso "Você foi escalado" e o encerramento das ofertas
    saem pelos signals de Escala (api/signals.py).
    """
    if escala.evento.data_fim <= timezone.now():
        raise RegraDeNegocio("O evento já terminou.", code='evento_encerrado')
    if escala.usuario_id:
        raise RegraDeNegocio("Esta vaga já foi preenchida.", code='vaga_ocupada')
    if not MembrosEquipe.objects.filter(usuario=usuario, equipe=escala.equipe, aprovado=True).exists():
        raise RegraDeNegocio("Essa pessoa não é membro da equipe.", code='nao_membro')
    if not mesmo_evento:
        onde = onde_serve_no_evento([(escala.evento_id, usuario.pk)]).get((escala.evento_id, usuario.pk))
        if onde:
            raise RegraDeNegocio(f"Essa pessoa já está escalada neste evento ({onde}).", code='ja_escalado')
    escala.usuario = usuario
    escala.save()
    return escala


def substituir_na_escala(escala, usuario, mesmo_evento=False):
    """Troca quem ainda não confirmou por outro membro; quem sai recebe um aviso.

    Impedimento ou troca à espera passam pela aprovação do pedido, não por aqui.
    """
    if escala.confirmada:
        raise RegraDeNegocio("Essa pessoa já confirmou a escala.", code='ja_confirmada')
    if _pedido_pendente(escala):
        raise RegraDeNegocio("Esta escala tem um pedido à espera; decida o pedido.", code='pedido_pendente')
    anterior_id = escala.usuario_id
    escala.usuario = None
    escalar_em_vaga(escala, usuario, mesmo_evento=mesmo_evento)
    if anterior_id:
        _avisar_saida_da_escala(anterior_id, escala, mensagens_push.substituido, Notification.PURPOSE_REPLACED)
    return escala


def _pedido_pendente(escala):
    return (Desistencia.objects.filter(escala=escala, aprovada=False).exists()
            or SolicitacaoTroca.objects.filter(escala_origem=escala, aprovada=False).exists())


def tirar_da_escala(escala):
    """Tira quem está escalado (confirmado ou não) e deixa a vaga em aberto: a equipe pode se
    oferecer e o líder escolhe depois. Quem sai recebe um aviso se o evento ainda não terminou.

    Impedimento ou troca à espera se resolvem aprovando o pedido (que já libera a vaga).
    """
    if not escala.usuario_id:
        raise RegraDeNegocio("Esta vaga já está em aberto.", code='vaga_aberta')
    if _pedido_pendente(escala):
        raise RegraDeNegocio("Esta escala tem um pedido à espera: aprove o pedido para deixar a vaga aberta.",
                             code='pedido_pendente')
    anterior_id = escala.usuario_id
    escala.clear_escala()
    if escala.evento.data_fim > timezone.now():
        _avisar_saida_da_escala(anterior_id, escala, mensagens_push.tirado_da_escala, Notification.PURPOSE_REMOVED)
    return escala


def excluir_escala(escala):
    """Exclui a função do evento (com ofertas e pedidos dela). Quem estava escalado é avisado se
    o evento ainda não terminou."""
    if escala.usuario_id and escala.evento.data_fim > timezone.now():
        # Sem escala_id: a escala deixa de existir, e o toque no aviso abre a lista de escalas.
        notificar_push(escala.usuario_id, *mensagens_push.funcao_excluida(escala),
                       tipo='saiu_da_escala', purpose=Notification.PURPOSE_REMOVED)
    escala.delete()


def escolhas_da_pessoa(usuario, equipes):
    """Para o líder escalar alguém num dia que a própria pessoa escolheu.

    Eventos dos próximos 60 dias (públicos ou das `equipes`) em que a pessoa marcou que pode
    servir (disponibilidade cobrindo o evento, sem Ocupado no horário, mesmo critério de
    escala.utils.usuarios_disponiveis_para_evento) num culto em que as `equipes` têm função,
    se ofereceu para uma vaga ou já está escalada. Cada item: {'evento', 'disponivel', 'ja_escalado_em', 'vagas'}; `vagas` são as
    vagas abertas das `equipes` no evento, cada uma com `se_ofereceu` (essas primeiro) e quantos
    outros podem ocupá-la (`outros_querem`, `outros_disponiveis`, como em Buracos na escala).
    `culto_da_equipe`: as `equipes` têm função no culto (o líder pode abrir a tela dele).

    `equipes`: as equipes do líder em que a pessoa é membro aprovado. A disponibilidade só conta
    para as equipes em que a pessoa escolheu servir (sem escolha = todas); vaga de equipe que ela
    deixou de fora só aparece se ela se ofereceu.
    """
    from disponivel.models import Disponivel
    from evento.models import Evento
    from ocupado.models import Ocupado

    from .utils import anotar_podem_servir

    agora = timezone.now()
    eventos = list(
        Evento.objects
        .filter(data_inicio__gt=agora, data_inicio__lte=agora + timedelta(days=DIAS_DE_VAGAS))
        .filter(Q(equipe__isnull=True) | Q(equipe__in=equipes))
        .annotate(
            tem_ocupado=Exists(Ocupado.objects.filter(
                usuario=usuario, data_inicio__lt=OuterRef('data_fim'), data_fim__gt=OuterRef('data_inicio'))),
        )
        .order_by('data_inicio')
    )
    if not eventos:
        return []
    ids = [e.pk for e in eventos]
    equipe_ids = set(Equipe.objects.filter(pk__in=[getattr(e, 'pk', e) for e in equipes]).values_list('pk', flat=True))
    disponibilidades = list(
        Disponivel.objects.filter(usuario=usuario, data_fim__gte=eventos[0].data_fim,
                                  data_inicio__lte=eventos[-1].data_inicio)
        .prefetch_related('equipes'))

    def equipes_em_que_pode(evento):
        """Equipes do líder para as quais a disponibilidade que cobre o evento vale."""
        valem = set()
        for disp in disponibilidades:
            if disp.data_inicio <= evento.data_inicio and disp.data_fim >= evento.data_fim:
                valem |= ({e.pk for e in disp.equipes.all()} or equipe_ids) & equipe_ids
        return valem

    ofereceu = set(
        ofertas_pendentes().filter(candidato=usuario, escala__evento_id__in=ids).values_list('escala_id', flat=True))
    vagas = {}
    for vaga in anotar_podem_servir(Escala.objects
                                    .filter(usuario__isnull=True, funcao__equipe__in=equipes, evento_id__in=ids)
                                    .select_related('evento', 'funcao__equipe')
                                    .order_by('funcao__equipe__nome', 'funcao__nome')):
        vaga.se_ofereceu = vaga.pk in ofereceu
        outros = [p for p in vaga.podem_servir if p['id'] != usuario.pk]
        vaga.outros_querem = sum(1 for p in outros if p['ofereceu'])
        vaga.outros_disponiveis = len(outros) - vaga.outros_querem
        vagas.setdefault(vaga.evento_id, []).append(vaga)
    escalado_em = set(Escala.objects.filter(usuario=usuario, evento_id__in=ids).values_list('evento_id', flat=True))
    # Cultos em que as equipes têm alguma função: só neles a disponibilidade serve para escalar
    # (e a tela do culto abre para o líder).
    funcoes_no_evento = {}
    for evento_id, equipe_id in (Escala.objects.filter(funcao__equipe__in=equipes, evento_id__in=ids)
                                 .values_list('evento_id', 'funcao__equipe_id').distinct()):
        funcoes_no_evento.setdefault(evento_id, set()).add(equipe_id)
    onde = onde_serve_no_evento((e, usuario.pk) for e in escalado_em)

    escolhas = []
    for evento in eventos:
        pode_em = set() if evento.tem_ocupado else equipes_em_que_pode(evento)
        disponivel = bool(pode_em)
        do_evento = sorted(vagas.get(evento.pk, []), key=lambda v: not v.se_ofereceu)
        if disponivel:
            do_evento = [v for v in do_evento if v.se_ofereceu or v.funcao.equipe_id in pode_em]
        se_ofereceu = any(v.se_ofereceu for v in do_evento)
        tem_funcao = funcoes_no_evento.get(evento.pk, set())
        if not ((tem_funcao & pode_em) or se_ofereceu or evento.pk in escalado_em):
            continue
        escolhas.append({
            'evento': evento,
            'culto_da_equipe': bool(tem_funcao),
            'disponivel': disponivel,
            'ja_escalado_em': onde.get((evento.pk, usuario.pk)),
            'vagas': do_evento,
        })
    return escolhas


def com_dias_escolhidos(usuario_ids, equipes):
    """Quem, entre `usuario_ids`, tem algum dia para o líder escolher nos próximos 60 dias: marcou
    disponibilidade num culto em que as `equipes` têm função (sem Ocupado no horário) ou se
    ofereceu para uma vaga delas. Mesma regra de escolhas_da_pessoa, em poucas consultas, para
    a lista de candidatos da vaga só mostrar o atalho "Dias" a quem tem o que ver.
    """
    from disponivel.models import Disponivel
    from ocupado.models import Ocupado

    usuario_ids = set(usuario_ids)
    if not usuario_ids:
        return set()
    agora = timezone.now()
    limite = agora + timedelta(days=DIAS_DE_VAGAS)
    com_dias = set(
        ofertas_pendentes().filter(candidato_id__in=usuario_ids, escala__funcao__equipe__in=equipes)
        .values_list('candidato_id', flat=True))
    eventos = list(
        Escala.objects
        .filter(funcao__equipe__in=equipes, evento__data_inicio__gt=agora, evento__data_inicio__lte=limite)
        .values_list('evento__data_inicio', 'evento__data_fim').distinct())
    if not eventos:
        return com_dias
    inicio, fim = min(e[0] for e in eventos), max(e[1] for e in eventos)
    disponiveis, ocupados = {}, {}
    for uid, ini, fi in (Disponivel.objects.para_equipes(equipes)
                         .filter(usuario_id__in=usuario_ids - com_dias, data_fim__gte=inicio, data_inicio__lte=fim)
                         .values_list('usuario_id', 'data_inicio', 'data_fim')):
        disponiveis.setdefault(uid, []).append((ini, fi))
    for uid, ini, fi in (Ocupado.objects.filter(usuario_id__in=disponiveis, data_fim__gt=inicio, data_inicio__lt=fim)
                         .values_list('usuario_id', 'data_inicio', 'data_fim')):
        ocupados.setdefault(uid, []).append((ini, fi))
    for uid, periodos in disponiveis.items():
        if any(any(ini <= e_ini and fi >= e_fim for ini, fi in periodos)
               and not any(o_ini < e_fim and o_fi > e_ini for o_ini, o_fi in ocupados.get(uid, []))
               for e_ini, e_fim in eventos):
            com_dias.add(uid)
    return com_dias


# ── Oferta para vaga (voluntário se oferece, líder aprova) ──

def vagas_abertas_para(usuario):
    """Vagas em aberto, nos próximos 60 dias, das equipes em que o usuário é membro aprovado.

    Ficam de fora os eventos em que ele já está escalado (em qualquer função).
    """
    agora = timezone.now()
    equipes = MembrosEquipe.objects.filter(usuario=usuario, aprovado=True).values('equipe_id')
    ja_escalado = Escala.objects.filter(usuario=usuario).values('evento_id')
    return (
        Escala.objects
        .filter(usuario__isnull=True, funcao__equipe__in=equipes,
                evento__data_inicio__gt=agora, evento__data_inicio__lte=agora + timedelta(days=DIAS_DE_VAGAS))
        .exclude(evento_id__in=ja_escalado)
    )


def vagas_visiveis_para(usuario):
    """Vagas que o voluntário vê (app e site), mesmo que alguém da equipe já esteja disponível:
    só some quando alguém é escalado. Cada vaga traz `me_ofereci`.
    """
    return list(
        vagas_abertas_para(usuario)
        .select_related('evento', 'funcao__equipe')
        .annotate(me_ofereci=Exists(
            Rendimento.objects.filter(escala=OuterRef('pk'), candidato=usuario, aprovada=False)))
        .order_by('evento__data_inicio', 'funcao__equipe__nome', 'funcao__nome')
    )


def ofertas_do_voluntario(usuario):
    """Vagas em que o voluntário se ofereceu e a liderança ainda não decidiu (aba Disponibilidade)."""
    return [v for v in vagas_visiveis_para(usuario) if v.me_ofereci]


def ofertas_pendentes(ate_o_fim=False):
    """Ofertas que ainda valem: não aprovadas, de vaga ainda aberta em evento futuro.

    `ate_o_fim`: inclui evento já começado que ainda não terminou (o líder pode aprovar durante o culto).
    """
    agora = timezone.now()
    evento = {'escala__evento__data_fim__gt': agora} if ate_o_fim else {'escala__evento__data_inicio__gt': agora}
    return Rendimento.objects.filter(aprovada=False, escala__usuario__isnull=True, **evento)


def oferecer_para_vaga(escala, usuario):
    if not vagas_abertas_para(usuario).filter(pk=escala.pk).exists():
        raise RegraDeNegocio("Esta vaga não está mais disponível para você.", code='vaga_indisponivel')
    oferta, _ = Rendimento.objects.get_or_create(escala=escala, candidato=usuario, aprovada=False)
    return oferta


def cancelar_oferta(escala, usuario):
    apagadas, _ = Rendimento.objects.filter(escala=escala, candidato=usuario, aprovada=False).delete()
    if not apagadas:
        raise RegraDeNegocio("Você não se ofereceu para esta vaga.", code='sem_oferta')


def aprovar_oferta(oferta, mesmo_evento=False):
    """Escala quem se ofereceu (push "Você foi escalado" pelo signal)."""
    return escalar_em_vaga(oferta.escala, oferta.candidato, mesmo_evento=mesmo_evento)


# Oferta recusada ou vaga que ficou com outra pessoa: sem push nem aviso (era notificação
# demais); a oferta só some da aba Disponibilidade de quem se ofereceu.

def recusar_oferta(oferta):
    oferta.delete()


def encerrar_ofertas(escala, escolhido_id):
    """Vaga preenchida: marca a oferta de quem ficou com ela e descarta as dos demais.

    Chamada pelo signal de Escala, então vale para app, site, auto-escalar e admin.
    """
    Rendimento.objects.filter(escala=escala, candidato_id=escolhido_id, aprovada=False).update(
        aprovada=True, data_aprovacao=timezone.now())
    Rendimento.objects.filter(escala=escala, aprovada=False).exclude(candidato_id=escolhido_id).delete()
