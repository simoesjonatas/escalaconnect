from datetime import datetime, time, timedelta

import requests
from celery import shared_task
from django.conf import settings
from django.utils import timezone

from escala.models import Escala
from escalaconnect import mensagens_push
from escalaconnect.push import notificar_push
from evento.models import Notification, NotificationAttempt

from . import push
from .models import Aviso, Device


@shared_task(bind=True, autoretry_for=(requests.RequestException,), retry_backoff=True, max_retries=3)
def enviar_push_task(self, usuario_id, titulo, corpo, tipo, purpose, escala_id=None, throttle_horas=0, dados=None):
    """Envia um push para todos os aparelhos ativos do usuário.

    Registra o envio em Notification/NotificationAttempt, como as tasks de e-mail.
    `tipo`, `escala_id` e `dados` vão no payload para o app abrir a tela certa ao toque.
    """
    devices = list(Device.objects.filter(usuario_id=usuario_id, ativo=True))
    if not devices:
        return 'sem_aparelho'

    # filter().first() em vez de get_or_create: com escala nula o unique_together
    # não impede duplicatas no banco.
    filtro = dict(escala_id=escala_id, usuario_id=usuario_id, channel=Notification.CHANNEL_PUSH, purpose=purpose)
    notif = Notification.objects.filter(**filtro).first() or Notification.objects.create(**filtro, last_status='queued')

    if throttle_horas and notif.last_sent_at and timezone.now() - notif.last_sent_at < timezone.timedelta(hours=throttle_horas):
        NotificationAttempt.objects.create(
            notification=notif, status='skipped',
            error_message=f'Throttle: já enviado nas últimas {throttle_horas}h',
        )
        return 'throttled'

    # Número no ícone do app: avisos ainda não lidos na caixa do app.
    nao_lidos = Aviso.objects.filter(usuario_id=usuario_id, lido_em__isnull=True).count()
    # O culto da escala, para avisos que abrem a tela do culto (ofertas para o líder).
    evento_id = Escala.objects.filter(pk=escala_id).values_list('evento_id', flat=True).first() if escala_id else None
    mensagens = [
        {
            'to': device.expo_token,
            'title': titulo,
            'body': corpo,
            'sound': 'default',
            'badge': nao_lidos,
            'data': {'tipo': tipo, 'escala_id': escala_id, 'evento_id': evento_id, **(dados or {})},
        }
        for device in devices
    ]
    try:
        tickets = push.enviar(mensagens)
    except requests.RequestException as erro:
        NotificationAttempt.objects.create(notification=notif, status='error', error_message=str(erro))
        notif.total_attempts += 1
        notif.last_status = 'error'
        notif.last_error = str(erro)
        notif.save(update_fields=['total_attempts', 'last_status', 'last_error', 'updated_at'])
        raise  # deixa o Celery re-tentar

    aguardando_recibo = {}
    for device, ticket in zip(devices, tickets):
        if ticket.get('status') == 'ok':
            aguardando_recibo[ticket['id']] = device.pk
        elif push.token_invalido(ticket):
            Device.objects.filter(pk=device.pk).update(ativo=False)

    status = 'sent' if aguardando_recibo else 'error'
    NotificationAttempt.objects.create(
        notification=notif, status=status,
        error_message='' if aguardando_recibo else 'Nenhum aparelho aceitou a notificação.',
        response_metadata={'tickets': tickets},
    )
    notif.total_attempts += 1
    if aguardando_recibo:
        notif.success_count += 1
        notif.last_sent_at = timezone.now()
    notif.last_status = status
    notif.save(update_fields=['total_attempts', 'success_count', 'last_sent_at', 'last_status', 'updated_at'])

    if aguardando_recibo:
        # A Expo só sabe se o aparelho ainda existe depois de entregar ao FCM/APNs.
        # Sem Celery Beat, a conferência é agendada aqui mesmo.
        verificar_recibos_push_task.apply_async(args=[aguardando_recibo], countdown=15 * 60)
    return status


@shared_task(autoretry_for=(requests.RequestException,), retry_backoff=True, max_retries=2)
def verificar_recibos_push_task(devices_por_ticket):
    """Desativa os aparelhos cujo recibo diz que o token não existe mais."""
    invalidos = [
        devices_por_ticket[ticket_id]
        for ticket_id, recibo in push.recibos(devices_por_ticket.keys()).items()
        if ticket_id in devices_por_ticket and push.token_invalido(recibo)
    ]
    return Device.objects.filter(pk__in=invalidos).update(ativo=False)


def _avisos_da_escala(escala):
    """[(momento, purpose, mensagem)] em ordem cronológica, conforme a confirmação atual.

    Quem não confirmou: pedido de confirmação na véspera, lembrete do dia (só cultos
    da tarde/noite, já que os da manhã têm o pedido na véspera) e última chamada.
    Quem confirmou: só o lembrete, sem tom de cobrança.
    """
    inicio = timezone.localtime(escala.evento.data_inicio)
    vespera = inicio.date() - timedelta(days=1)

    def no_horario(dia, hora):
        return timezone.make_aware(datetime.combine(dia, time(hora)))

    if inicio.hour < settings.LEMBRETE_CORTE_HORA:
        lembrete = no_horario(vespera, settings.LEMBRETE_VESPERA_HORA)
    else:
        lembrete = no_horario(inicio.date(), settings.LEMBRETE_DIA_HORA)
    lembrete = (lembrete, Notification.PURPOSE_DAY_REMINDER, mensagens_push.lembrete_da_escala)

    if escala.confirmada:
        return [lembrete]
    avisos = [(no_horario(vespera, settings.CONFIRMACAO_VESPERA_HORA),
               Notification.PURPOSE_CONFIRM_EVE, mensagens_push.pedido_de_confirmacao)]
    if lembrete[0].date() == inicio.date():
        avisos.append(lembrete)
    avisos.append((inicio - timedelta(hours=settings.LEMBRETE_EVENTO_HORAS),
                   Notification.PURPOSE_EVENT_SOON, mensagens_push.ultima_chamada))
    return sorted(avisos, key=lambda aviso: aviso[0])


@shared_task
def lembretes_de_escala():
    """Lembretes pelo app de quem está escalado nos próximos dois dias (ver settings).

    Roda a cada 10 minutos (CELERY_BEAT_SCHEDULE). Em cada escala, só o aviso mais
    recente que já venceu é enviado, e uma única vez: se o beat ficou parado ou a
    pessoa foi escalada em cima da hora, ela recebe só o aviso que faz sentido agora,
    não todos os atrasados. Se a escala mudar de pessoa, a nova é avisada. Só push.
    """
    agora = timezone.now()
    escalas = list(
        Escala.objects
        .filter(usuario__isnull=False, evento__data_inicio__gt=agora,
                evento__data_inicio__lte=agora + timedelta(hours=48))
        .select_related('evento', 'funcao')
    )
    enviados = set(
        Notification.objects
        .filter(escala__in=escalas, channel=Notification.CHANNEL_PUSH, success_count__gt=0)
        .values_list('escala_id', 'usuario_id', 'purpose')
    )
    enfileirados = 0
    for escala in escalas:
        vencidos = [aviso for aviso in _avisos_da_escala(escala) if aviso[0] <= agora]
        if not vencidos:
            continue
        _, purpose, mensagem = vencidos[-1]
        if (escala.pk, escala.usuario_id, purpose) in enviados:
            continue
        enfileirados += notificar_push(
            escala.usuario_id, *mensagem(escala),
            # 'escalado' é o tipo que o app já sabe abrir na tela da escala.
            tipo='escalado', purpose=purpose, escala_id=escala.pk, throttle_horas=24,
        )
    return enfileirados


def _emails_da_escala(escala):
    """[(momento, purpose)] dos e-mails de quem não recebe push e ainda não confirmou, em ordem."""
    inicio = timezone.localtime(escala.evento.data_inicio)

    def no_horario(dia, hora):
        return timezone.make_aware(datetime.combine(dia, time(hora)))

    return [
        (no_horario(inicio.date() - timedelta(days=settings.EMAIL_LEMBRETE_DIAS_ANTES), settings.EMAIL_LEMBRETE_HORA),
         Notification.PURPOSE_CONFIRM_AHEAD),
        (no_horario(inicio.date() - timedelta(days=1), settings.CONFIRMACAO_VESPERA_HORA),
         Notification.PURPOSE_CONFIRM_EVE),
    ]


# Um pedido de confirmação por e-mail (do líder ou automático) há menos que isto segura o próximo.
EMAIL_INTERVALO_MINIMO = timedelta(hours=12)


@shared_task
def lembretes_por_email():
    """Pede por e-mail a confirmação de quem não recebe push (sem o app ou com as notificações
    desligadas): dias antes e na véspera (ver settings). Quem já confirmou não recebe nada.

    Mesma regra do push: em cada escala só o pedido mais recente que já venceu, uma vez só.
    Fora do horário comercial (EMAIL_LEMBRETE_INICIO_HORA a FIM_HORA) espera a próxima rodada.
    Escala com impedimento ou troca à espera fica de fora: a pessoa já avisou que não vai.
    """
    from escalaconnect import monitor_fila
    from escalaconnect.tasks import enviar_email_confirmacao_task

    if not settings.EMAIL_LEMBRETE_ATIVO:
        return 0
    agora = timezone.now()
    if not settings.EMAIL_LEMBRETE_INICIO_HORA <= timezone.localtime(agora).hour < settings.EMAIL_LEMBRETE_FIM_HORA:
        return 0
    com_push = Device.objects.filter(ativo=True).values('usuario_id')
    escalas = list(
        Escala.objects
        .filter(usuario__isnull=False, confirmada=False, evento__data_inicio__gt=agora,
                evento__data_inicio__lte=agora + timedelta(days=settings.EMAIL_LEMBRETE_DIAS_ANTES + 1))
        .exclude(usuario__email='')
        .exclude(usuario__email__isnull=True)
        .exclude(usuario_id__in=com_push)
        .select_related('evento')
    )
    emails = Notification.objects.filter(escala__in=escalas, channel=Notification.CHANNEL_EMAIL)
    enviados = set(emails.filter(success_count__gt=0).values_list('escala_id', 'usuario_id', 'purpose'))
    recentes = set(emails.filter(last_sent_at__gt=agora - EMAIL_INTERVALO_MINIMO).values_list('escala_id', 'usuario_id'))
    enfileirados = 0
    for escala in escalas:
        vencidos = [purpose for momento, purpose in _emails_da_escala(escala) if momento <= agora]
        if not vencidos:
            continue
        purpose = vencidos[-1]
        chave = (escala.pk, escala.usuario_id)
        if (*chave, purpose) in enviados or chave in recentes:
            continue
        if escala.has_impedimento() or escala.has_solicitacao_troca_aberta():
            continue
        try:
            enviar_email_confirmacao_task.delay(escala.pk, purpose, usuario_id=escala.usuario_id)
        except Exception as erro:
            monitor_fila.falhou_ao_enfileirar('Lembrete por e-mail', erro)
            break
        monitor_fila.enfileirou()
        enfileirados += 1
    return enfileirados


# Mais ofertas para o mesmo culto dentro deste tempo não tocam o celular do líder de novo:
# só atualizam o aviso da caixa ("3 pessoas querem servir").
JANELA_DE_OFERTAS = timedelta(hours=12)


def ofertas_da_semana(lider_id):
    """Ofertas ainda abertas, nas vagas das equipes do líder, para cultos dos próximos OFERTAS_LIDER_DIAS dias."""
    from escala.services import ofertas_pendentes

    return (
        ofertas_pendentes()
        .filter(escala__funcao__equipe__lideranca__usuario_id=lider_id,
                escala__evento__data_inicio__lte=timezone.now() + timedelta(days=settings.OFERTAS_LIDER_DIAS))
        .exclude(candidato_id=lider_id)
        .distinct()
    )


def _mensagem_do_culto(ofertas):
    """Uma pessoa (mesmo em várias vagas do culto): o nome e as funções. Várias: quantas pessoas."""
    pessoas = {o.candidato_id for o in ofertas}
    if len(pessoas) == 1:
        return mensagens_push.lider_oferta(ofertas)
    return mensagens_push.lider_ofertas(ofertas[0].escala.evento, len(pessoas))


def avisar_ofertas(lider_id):
    """Avisa o líder das ofertas dos cultos desta semana que ele ainda não viu, num push só.

    Oferta para culto mais distante não avisa: o líder é avisado quando o culto entra na semana,
    se a vaga ainda estiver aberta (avisar_ofertas_da_semana, todo dia). Cada culto avisado ganha
    um aviso na caixa (tocar abre o culto). Culto com aviso nas últimas 12h não toca o celular de
    novo: o aviso dele é atualizado ("3 pessoas querem servir") e volta a ficar não lido.
    """
    agora = timezone.now()
    por_culto = {}
    for oferta in ofertas_da_semana(lider_id).select_related('candidato', 'escala__evento', 'escala__funcao') \
            .order_by('escala__evento__data_inicio', 'pk'):
        por_culto.setdefault(oferta.escala.evento_id, []).append(oferta)
    avisos = Aviso.objects.filter(usuario_id=lider_id, purpose=Notification.PURPOSE_LEADER_OFFER,
                                  escala__evento_id__in=por_culto).order_by('-criado_em')
    ultimo_aviso = {}
    for aviso in avisos.select_related('escala'):
        ultimo_aviso.setdefault(aviso.escala.evento_id, aviso)

    novos = []
    for evento_id, ofertas in por_culto.items():
        aviso = ultimo_aviso.get(evento_id)
        if aviso and aviso.criado_em >= max(o.data_candidatura for o in ofertas):
            continue  # o líder já foi avisado depois da última oferta deste culto
        if aviso and aviso.criado_em >= agora - JANELA_DE_OFERTAS:
            aviso.titulo, aviso.corpo = _mensagem_do_culto(ofertas)
            aviso.lido_em = None
            aviso.save(update_fields=['titulo', 'corpo', 'lido_em'])
            continue
        novos.append(ofertas)
    if not novos:
        return 0

    for ofertas in novos:
        titulo, corpo = _mensagem_do_culto(ofertas)
        Aviso.objects.create(usuario_id=lider_id, titulo=titulo[:120], corpo=corpo[:255], tipo='oferta_lider',
                             purpose=Notification.PURPOSE_LEADER_OFFER, escala_id=ofertas[0].escala_id)
    # Vários cultos: um push só, com o resumo; o toque abre o culto mais próximo
    # ('oferta_lider' com escala abre a tela do culto no app).
    titulo, corpo = (_mensagem_do_culto(novos[0]) if len(novos) == 1
                     else mensagens_push.lider_ofertas_em_cultos([o for ofertas in novos for o in ofertas]))
    notificar_push(lider_id, titulo, corpo, tipo='oferta_lider', purpose=Notification.PURPOSE_LEADER_OFFER,
                   escala_id=novos[0][0].escala_id, guardar_aviso=False)
    return len(novos)


@shared_task
def avisar_ofertas_ao_lider(lider_id, oferta_id):
    """Oferta nova num culto desta semana: espera OFERTAS_LIDER_ESPERA e avisa o líder. Só a tarefa da
    última oferta da sequência envia, para quem se oferece em vários cultos gerar um push só."""
    if ofertas_da_semana(lider_id).filter(pk__gt=oferta_id).exists():
        return 'aguardando'  # chegou outra oferta depois: a tarefa dela avisa tudo junto
    return avisar_ofertas(lider_id)


@shared_task
def avisar_ofertas_da_semana():
    """Todo dia: avisa os líderes das ofertas dos cultos que entraram na semana com a vaga ainda aberta."""
    from equipe.models import Lideranca

    total = 0
    for lider_id in Lideranca.objects.values_list('usuario_id', flat=True).distinct():
        total += avisar_ofertas(lider_id)
    return total


def avisar_vagas(lider_id, equipe_ids, datas):
    """Vagas ainda abertas, nas equipes do líder, em cultos dos dias `datas`: um push só.

    Cada culto ganha um aviso na caixa (tocar abre o culto). Culto já avisado hoje não repete,
    para a tarefa poder rodar de novo no mesmo dia sem duplicar.
    """
    from escala.services import ofertas_pendentes

    vagas = list(
        Escala.objects
        .filter(usuario__isnull=True, funcao__equipe_id__in=equipe_ids,
                evento__data_inicio__gt=timezone.now(), evento__data_inicio__date__in=datas)
        .select_related('evento', 'funcao')
        .order_by('evento__data_inicio', 'funcao__nome', 'pk')
    )
    inicio_do_dia = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    ja_avisados = set(Aviso.objects.filter(usuario_id=lider_id, purpose=Notification.PURPOSE_LEADER_VACANCY,
                                           criado_em__gte=inicio_do_dia).values_list('escala__evento_id', flat=True))
    por_culto = {}
    for vaga in vagas:
        if vaga.evento_id not in ja_avisados:
            por_culto.setdefault(vaga.evento_id, []).append(vaga)
    if not por_culto:
        return 0

    # Quem já se ofereceu para essas vagas (o líder pode escalar na hora).
    quem_ofereceu = {}
    for evento_id, candidato_id in (ofertas_pendentes()
                                    .filter(escala__in=[v for vs in por_culto.values() for v in vs])
                                    .exclude(candidato_id=lider_id)
                                    .values_list('escala__evento_id', 'candidato_id')):
        quem_ofereceu.setdefault(evento_id, set()).add(candidato_id)

    for evento_id, vagas_do_culto in por_culto.items():
        titulo, corpo = mensagens_push.lider_vagas_do_culto(vagas_do_culto, len(quem_ofereceu.get(evento_id, ())))
        Aviso.objects.create(usuario_id=lider_id, titulo=titulo[:120], corpo=corpo[:255], tipo='oferta_lider',
                             purpose=Notification.PURPOSE_LEADER_VACANCY, escala_id=vagas_do_culto[0].pk)
    # Vários cultos: um push só, com o resumo; o toque abre o culto mais próximo ('oferta_lider' com
    # escala abre a tela do culto no app, que já existe na versão das lojas).
    cultos = list(por_culto.values())
    if len(cultos) == 1:
        titulo, corpo = mensagens_push.lider_vagas_do_culto(cultos[0], len(quem_ofereceu.get(cultos[0][0].evento_id, ())))
    else:
        pessoas = set().union(*quem_ofereceu.values()) if quem_ofereceu else set()
        titulo, corpo = mensagens_push.lider_vagas_em_cultos([v for vs in cultos for v in vs], len(pessoas))
    notificar_push(lider_id, titulo, corpo, tipo='oferta_lider', purpose=Notification.PURPOSE_LEADER_VACANCY,
                   escala_id=cultos[0][0].pk, guardar_aviso=False)
    return len(cultos)


@shared_task
def avisar_vagas_aos_lideres():
    """Todo dia às VAGAS_LIDER_HORA: lembra cada líder das vagas ainda abertas nos cultos que estão a
    VAGAS_LIDER_DIAS dias (padrão 5, 3 e véspera). Só o líder; a equipe não é chamada."""
    from equipe.models import Lideranca

    if not settings.VAGAS_LIDER_ATIVO:
        return 0
    hoje = timezone.localdate()
    datas = [hoje + timedelta(days=d) for d in settings.VAGAS_LIDER_DIAS]
    # Só as equipes em que a pessoa é líder de fato (admin sem liderança não recebe de todas).
    equipes_por_lider = {}
    for lider_id, equipe_id in Lideranca.objects.values_list('usuario_id', 'equipe_id'):
        equipes_por_lider.setdefault(lider_id, set()).add(equipe_id)
    return sum(avisar_vagas(lider_id, equipes, datas) for lider_id, equipes in equipes_por_lider.items())


DIAS_DE_AVISOS = 60


@shared_task
def limpar_avisos_antigos():
    """Apaga da caixa do app os avisos com mais de 60 dias (roda uma vez por dia)."""
    apagados, _ = Aviso.objects.filter(criado_em__lt=timezone.now() - timedelta(days=DIAS_DE_AVISOS)).delete()
    return apagados


# ── Escala fixa (escala/fixa.py) ──

@shared_task
def avisar_escala_fixa_task(usuario_id):
    """Um push com todos os cultos que a escala fixa preencheu para a pessoa (agendado com espera)."""
    from escala.fixa import avisar_escalas_pendentes

    return avisar_escalas_pendentes(usuario_id)


@shared_task
def aplicar_escalas_fixas():
    """Rede de segurança diária: preenche pela escala fixa os cultos que ficaram sem (evento com data
    alterada, cadastro por um caminho antigo). Não repete o que já foi preenchido."""
    from escala.fixa import aplicar_escala_fixa
    from escala.models import EscalaFixa

    preenchidas = 0
    for fixa in EscalaFixa.objects.filter(ativa=True).select_related('equipe'):
        preenchidas += aplicar_escala_fixa(fixa.equipe)['preenchidas']
    return preenchidas


# ── Chat do culto (escala/chat.py) ──

@shared_task
def avisar_chat_task(evento_id, equipe_id):
    """Push agrupado das mensagens novas numa conversa do culto (agendado com espera)."""
    from escala.chat import avisar_mensagens_novas

    return avisar_mensagens_novas(evento_id, equipe_id)


@shared_task
def avisar_direto_no_chat_task(mensagem_id):
    """Push na hora para quem foi marcado com @ ou teve a mensagem respondida no chat do culto."""
    from escala.chat import avisar_direto

    return avisar_direto(mensagem_id)


@shared_task
def apagar_chats_antigos():
    """Apaga as conversas dos cultos que terminaram há mais de 7 dias."""
    from escala.chat import apagar_conversas_antigas

    return apagar_conversas_antigas()


# ── Comunicados (api/comunicados.py) ──

@shared_task
def enviar_comunicado_task(comunicado_id):
    """Push para quem tem o app e e-mail para os outros (rodar de novo não repete aviso nem e-mail)."""
    from .comunicados import entregar

    return entregar(comunicado_id)
