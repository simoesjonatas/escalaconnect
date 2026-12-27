import logging
from datetime import timedelta

from django.db import transaction
from django.utils import formats, timezone

from escalaconnect import monitor_fila

logger = logging.getLogger(__name__)


def notificar_push(usuario_id, titulo, corpo, tipo, purpose, escala_id=None, throttle_horas=0, guardar_aviso=True,
                   dados=None):
    """Guarda o aviso na caixa do app e enfileira o push, depois do commit da transação atual.

    O aviso fica guardado mesmo sem aparelho; o push só sai para quem tem o app.
    `guardar_aviso=False`: só o push (quem chama já guardou os avisos, como no resumo de ofertas).
    `dados`: mais campos no payload, para o app abrir a tela certa (ex.: a conversa do chat).
    Devolve True só quando enfileirou o push. Import tardio de api.*: os services
    dos outros apps chamam esta função e a API depende deles, não o contrário.
    """
    if not usuario_id:
        return False
    from api.models import Aviso, Device
    from api.tasks import enviar_push_task

    repetido = throttle_horas and Aviso.objects.filter(
        usuario_id=usuario_id, escala_id=escala_id, purpose=purpose,
        criado_em__gte=timezone.now() - timedelta(hours=throttle_horas),
    ).exists()
    if guardar_aviso and not repetido:
        Aviso.objects.create(
            usuario_id=usuario_id, titulo=titulo[:120], corpo=corpo[:255], tipo=tipo, purpose=purpose,
            escala_id=escala_id,
        )

    if not Device.objects.filter(usuario_id=usuario_id, ativo=True).exists():
        return False

    def enfileirar():
        # Roda depois do commit: se a fila (Redis) estiver fora, o que o usuário fez já foi salvo e
        # não pode virar erro 500 — o push se perde, o aviso continua na caixa do app.
        # Mas não em silêncio: o monitor da fila avisa os admins por e-mail (com limite).
        try:
            enviar_push_task.delay(
                usuario_id, titulo, corpo, tipo, purpose, escala_id=escala_id, throttle_horas=throttle_horas,
                **({'dados': dados} if dados else {}))
        except Exception as erro:
            logger.exception('Push não enfileirado (fila indisponível): usuário %s, %s', usuario_id, purpose)
            monitor_fila.falhou_ao_enfileirar('Push', erro)
        else:
            monitor_fila.enfileirou()

    transaction.on_commit(enfileirar)
    return True


def quando(evento):
    """'dom, 04/10 às 19:00', no fuso local, para o corpo das notificações."""
    return formats.date_format(timezone.localtime(evento.data_inicio), 'D, d/m \\à\\s H:i')
