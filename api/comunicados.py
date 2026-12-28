"""Comunicados: o líder escreve para a equipe e o admin para todos do app (ou só para os líderes).

Cada pessoa recebe um push e o comunicado fica no sino do app; quem não tem o app (nenhum aparelho
ativo) recebe por e-mail. O envio roda no Celery (api.tasks.enviar_comunicado_task).
"""
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from equipe.models import Equipe, Lideranca, MembrosEquipe
from equipe.services import equipes_lideradas
from escalaconnect.push import notificar_push
from escalaconnect.regras import RegraDeNegocio
from evento.models import Notification, NotificationAttempt

from .models import Aviso, Comunicado, Device, DestinatarioDoComunicado

logger = logging.getLogger(__name__)

TIPO = 'comunicado'


def _admin(usuario):
    return usuario.is_staff or usuario.is_superuser


def _ativos():
    return get_user_model().objects.filter(is_active=True)


def pessoas(para, equipe=None):
    """Quem recebe: integrantes aprovados e líderes da equipe, todos do app ou só os líderes."""
    if para == Comunicado.PARA_EQUIPE:
        ids = set(MembrosEquipe.objects.filter(equipe=equipe, aprovado=True).values_list('usuario_id', flat=True))
        ids |= set(Lideranca.objects.filter(equipe=equipe).values_list('usuario_id', flat=True))
        return _ativos().filter(pk__in=ids)
    if para == Comunicado.PARA_LIDERES:
        return _ativos().filter(pk__in=Lideranca.objects.values('usuario_id'))
    return _ativos()


def _contagem(qs, autor):
    """Quantos recebem (sem contar quem escreve) e quantos têm o app (os outros vão por e-mail)."""
    qs = qs.exclude(pk=autor.pk)
    total = qs.count()
    no_app = qs.filter(devices__ativo=True).distinct().count()
    return {'pessoas': total, 'no_app': no_app, 'por_email': qs.exclude(devices__ativo=True).exclude(email='').count()}


def destinos(usuario):
    """Para onde a pessoa pode mandar: as equipes que lidera e, se for admin, todos e só líderes."""
    opcoes = []
    if _admin(usuario):
        opcoes.append({'para': Comunicado.PARA_TODOS, 'equipe_id': None, 'rotulo': 'Todos do app',
                       **_contagem(pessoas(Comunicado.PARA_TODOS), usuario)})
        opcoes.append({'para': Comunicado.PARA_LIDERES, 'equipe_id': None, 'rotulo': 'Só os líderes',
                       **_contagem(pessoas(Comunicado.PARA_LIDERES), usuario)})
    for equipe in equipes_lideradas(usuario).order_by('nome'):
        opcoes.append({'para': Comunicado.PARA_EQUIPE, 'equipe_id': equipe.pk, 'rotulo': f'Equipe {equipe.nome}',
                       **_contagem(pessoas(Comunicado.PARA_EQUIPE, equipe), usuario)})
    return opcoes


def remetente(comunicado):
    """'Ana Souza · líder da equipe Som' ou 'Ana Souza · administração'."""
    autor = comunicado.autor
    nome = (autor.get_full_name() or autor.username) if autor else 'Escala Connect'
    if comunicado.para == Comunicado.PARA_EQUIPE and comunicado.equipe:
        return f'{nome} · líder da equipe {comunicado.equipe.nome}'
    return f'{nome} · administração'


def para_quem(comunicado):
    if comunicado.para == Comunicado.PARA_EQUIPE and comunicado.equipe:
        return f'Equipe {comunicado.equipe.nome}'
    return dict(Comunicado.DESTINOS).get(comunicado.para, '')


def enviar(autor, para, titulo, texto, equipe_id=None):
    """Cria o comunicado com os destinatários e agenda o envio. Devolve o comunicado."""
    titulo, texto = (titulo or '').strip(), (texto or '').strip()
    if not titulo or not texto:
        raise RegraDeNegocio('Escreva o título e a mensagem.', code='vazio')
    if len(texto) > Comunicado.TAMANHO_MAXIMO:
        raise RegraDeNegocio(f'A mensagem passa de {Comunicado.TAMANHO_MAXIMO} caracteres.', code='longo')

    equipe = None
    if para == Comunicado.PARA_EQUIPE:
        equipe = Equipe.objects.filter(pk=equipe_id).first() if equipe_id else None
        if equipe is None or not equipes_lideradas(autor).filter(pk=equipe.pk).exists():
            raise RegraDeNegocio('Você só pode mandar comunicados para as equipes que lidera.', code='sem_permissao')
    elif para in (Comunicado.PARA_TODOS, Comunicado.PARA_LIDERES):
        if not _admin(autor):
            raise RegraDeNegocio('Só a administração manda comunicados para todos.', code='sem_permissao')
    else:
        raise RegraDeNegocio('Escolha para quem vai o comunicado.', code='destino_invalido')

    ids = list(pessoas(para, equipe).exclude(pk=autor.pk).values_list('pk', flat=True))
    if not ids:
        raise RegraDeNegocio('Ninguém para receber este comunicado.', code='sem_destinatarios')

    with transaction.atomic():
        comunicado = Comunicado.objects.create(autor=autor, para=para, equipe=equipe, titulo=titulo, texto=texto)
        DestinatarioDoComunicado.objects.bulk_create(
            DestinatarioDoComunicado(comunicado=comunicado, usuario_id=i) for i in ids)
        transaction.on_commit(lambda: _agendar(comunicado.pk))
    return comunicado


def _agendar(comunicado_id):
    from escalaconnect import monitor_fila

    from .tasks import enviar_comunicado_task
    try:
        enviar_comunicado_task.delay(comunicado_id)
    except Exception as erro:
        # Sem a fila, manda aqui mesmo: são poucas pessoas e o comunicado não pode se perder.
        logger.exception('Comunicado %s não enfileirado: enviando direto', comunicado_id)
        monitor_fila.falhou_ao_enfileirar('Comunicado', erro)
        entregar(comunicado_id)


def entregar(comunicado_id):
    """Guarda o aviso no sino de cada um, manda o push para quem tem o app e o e-mail para os outros."""
    comunicado = Comunicado.objects.select_related('autor', 'equipe').filter(pk=comunicado_id).first()
    if comunicado is None:
        return {'push': 0, 'email': 0}
    de = remetente(comunicado)
    titulo = comunicado.titulo[:120]
    corpo = f'{de}: {comunicado.texto}'
    destinatarios = list(comunicado.destinatarios.select_related('usuario'))
    # Só cria os avisos que faltam (a task pode ser re-tentada).
    ja_avisados = set(Aviso.objects.filter(comunicado=comunicado).values_list('usuario_id', flat=True))
    Aviso.objects.bulk_create(
        Aviso(usuario_id=d.usuario_id, titulo=titulo, corpo=corpo[:255], tipo=TIPO,
              purpose=Notification.PURPOSE_COMUNICADO, comunicado=comunicado)
        for d in destinatarios if d.usuario_id not in ja_avisados
    )
    com_app = set(Device.objects.filter(usuario_id__in=[d.usuario_id for d in destinatarios], ativo=True)
                  .values_list('usuario_id', flat=True))
    push = email = 0
    for d in destinatarios:
        if d.usuario_id in com_app:
            if notificar_push(d.usuario_id, titulo, corpo[:180], TIPO, Notification.PURPOSE_COMUNICADO,
                              guardar_aviso=False, dados={'comunicado_id': comunicado.pk}):
                push += 1
        elif d.usuario.email and not d.por_email and _enviar_email(comunicado, d.usuario, de):
            d.por_email = True
            d.save(update_fields=['por_email'])
            email += 1
    return {'push': push, 'email': email}


def _enviar_email(comunicado, usuario, de):
    contexto = {
        'usuario_nome': usuario.first_name or usuario.get_username(),
        'titulo': comunicado.titulo,
        'texto': comunicado.texto,
        'remetente': de,
        'site_url': settings.SITE_URL,
    }
    notif = Notification.objects.filter(
        escala=None, usuario=usuario, channel=Notification.CHANNEL_EMAIL, purpose=Notification.PURPOSE_COMUNICADO,
    ).first() or Notification.objects.create(
        escala=None, usuario=usuario, channel=Notification.CHANNEL_EMAIL, purpose=Notification.PURPOSE_COMUNICADO,
        last_status='queued')
    try:
        msg = EmailMultiAlternatives(
            subject=f'Comunicado: {comunicado.titulo}',
            body=f"{contexto['usuario_nome']},\n\n{comunicado.texto}\n\n{de}",
            to=[usuario.email],
        )
        msg.attach_alternative(render_to_string('email/comunicado.html', contexto), 'text/html')
        ok = bool(msg.send())
        erro = '' if ok else 'EmailBackend retornou 0'
    except Exception as e:  # um e-mail com problema não pode parar os outros
        logger.exception('E-mail do comunicado %s para %s falhou', comunicado.pk, usuario.pk)
        ok, erro = False, str(e)
    NotificationAttempt.objects.create(notification=notif, status='sent' if ok else 'error', error_message=erro,
                                       response_metadata={'comunicado_id': comunicado.pk})
    notif.total_attempts += 1
    notif.last_status = 'sent' if ok else 'error'
    notif.last_error = erro
    if ok:
        notif.success_count += 1
        notif.last_sent_at = timezone.now()
    notif.save(update_fields=['total_attempts', 'success_count', 'last_sent_at', 'last_status', 'last_error',
                              'updated_at'])
    return ok


def visivel_para(usuario):
    """Comunicados que a pessoa recebeu ou mandou."""
    from django.db.models import Q
    return Comunicado.objects.filter(Q(destinatarios__usuario=usuario) | Q(autor=usuario)).distinct()


def marcar_lido(comunicado, usuario):
    agora = timezone.now()
    DestinatarioDoComunicado.objects.filter(comunicado=comunicado, usuario=usuario, lido_em__isnull=True) \
        .update(lido_em=agora)
    Aviso.objects.filter(comunicado=comunicado, usuario=usuario, lido_em__isnull=True).update(lido_em=agora)
