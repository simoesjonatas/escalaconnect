from celery import shared_task
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone, formats
from django.urls import reverse
from django.conf import settings

from escala.models import Escala
from evento.models import Notification, NotificationAttempt  # <- agora vem de evento.models
from escalaconnect.confirmacao import token_de_confirmacao

# @shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
# Pedidos automáticos (api.tasks.lembretes_por_email) para quem não recebe push: vão com o convite
# para baixar o app e não saem se a pessoa confirmou ou deixou a escala enquanto o e-mail esperava na fila.
AUTOMATICOS = (Notification.PURPOSE_CONFIRM_AHEAD, Notification.PURPOSE_CONFIRM_EVE)


def _dia(inicio):
    """'hoje', 'amanhã' ou 'domingo, 29/11' (inicio já no fuso local)."""
    dias = (inicio.date() - timezone.localdate()).days
    if dias == 0:
        return "hoje"
    if dias == 1:
        return "amanhã"
    return formats.date_format(inicio, "l, d/m", use_l10n=True).lower()


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3, rate_limit="30/m")
def enviar_email_confirmacao_task(self, escala_id: int, purpose: str = Notification.PURPOSE_CONFIRM,
                                  usuario_id: int = None):
    """E-mail pedindo para confirmar a escala: botão do líder (PURPOSE_CONFIRM/REMINDER) ou automático."""
    # carrega escala + relacionamentos
    escala = (
        Escala.objects
        .select_related("usuario", "evento", "funcao", "funcao__equipe")
        .get(pk=escala_id)
    )
    usuario = escala.usuario
    evento = escala.evento
    automatico = purpose in AUTOMATICOS
    if automatico and (escala.confirmada or not usuario or (usuario_id and usuario.pk != usuario_id)):
        return "dispensado"

    # 1) registro de acompanhamento da notificação (1 por combinação)
    notif, _ = Notification.objects.get_or_create(
        escala=escala,
        usuario=usuario,
        channel=Notification.CHANNEL_EMAIL,
        purpose=purpose,
        defaults={"last_status": "queued"},
    )

    # throttling: não enviar se já mandou há < 6h
    if notif.last_sent_at and (timezone.now() - notif.last_sent_at).total_seconds() < 6 * 3600:
        NotificationAttempt.objects.create(
            notification=notif, status="skipped",
            error_message="Throttle: já enviado nas últimas 6h",
            response_metadata={"reason": "throttle_6h"}
        )
        # notif.last_status = "skipped"
        notif.last_error = "Throttle 6h"
        notif.save(update_fields=["last_status", "last_error", "updated_at"])
        return "throttled"

    # 2) contexto do e-mail (formatos pt-BR), no horário de Brasília: o banco guarda em UTC
    # e date_format não converte (sem isto, culto das 09:45 saía como 12:45).
    inicio = timezone.localtime(evento.data_inicio)
    evento_data = formats.date_format(inicio, "l, d \\d\\e F \\d\\e Y", use_l10n=True)
    evento_hora = formats.date_format(inicio, "H:i", use_l10n=True)

    confirm_url = _build_confirm_url(escala)

    contexto = {
        "usuario_nome": (getattr(usuario, "first_name", "") or usuario.get_username()) if usuario else "Colaborador(a)",
        "evento_nome": evento.nome,
        "evento_data": evento_data,
        "evento_hora": evento_hora,
        "equipe_nome": getattr(escala.funcao.equipe, "nome", None) if escala.funcao else None,
        "funcao_nome": getattr(escala.funcao, "nome", None),
        "confirm_url": confirm_url,
        "chamada": "",
        "sugerir_app": automatico,
        "app_android_url": settings.APP_ANDROID_URL,
        "app_ios_url": settings.APP_IOS_URL,
    }

    assunto = f"Confirmação de Escala: {evento.nome} - ESCALA CONNECT - PIBVP"
    if automatico:
        dia = _dia(inicio)
        contexto["chamada"] = f"Sua escala é {dia}, às {evento_hora}, e você ainda não confirmou."
        assunto = f"Confirme sua escala: {evento.nome} ({dia}, {evento_hora})"
    corpo_html = render_to_string("email/confirmacao_email.html", contexto)
    corpo_txt = f"{contexto['usuario_nome']}, confirme sua presença: {confirm_url}"

    # 3) envio + log
    try:
        to_email = [usuario.email] if (usuario and usuario.email) else []
        if not to_email:
            raise Exception("Usuário sem e-mail cadastrado.")

        msg = EmailMultiAlternatives(subject=assunto, body=corpo_txt, to=to_email)
        msg.attach_alternative(corpo_html, "text/html")
        send_result = msg.send()  # 1=ok, 0=nok

        status = "sent" if send_result else "error"
        error_message = "" if send_result else "EmailBackend retornou 0 (nenhum destinatário aceito)."

        NotificationAttempt.objects.create(
            notification=notif, status=status,
            error_message=error_message,
            response_metadata={"send_result": send_result},
        )

        notif.total_attempts += 1
        if status == "sent":
            notif.success_count += 1
            notif.last_sent_at = timezone.now()
        notif.last_status = status
        notif.last_error = error_message
        notif.last_response = str({"send_result": send_result})
        notif.save(update_fields=[
            "total_attempts", "success_count", "last_sent_at",
            "last_status", "last_error", "last_response", "updated_at"
        ])

        if status != "sent":
            raise Exception(error_message)

        return "ok"

    except Exception as e:
        NotificationAttempt.objects.create(
            notification=notif, status="error", error_message=str(e)
        )
        notif.total_attempts += 1
        notif.last_status = "error"
        notif.last_error = str(e)
        notif.save(update_fields=["total_attempts", "last_status", "last_error", "updated_at"])
        raise  # deixa o Celery re-tentar

def _build_confirm_url(escala) -> str:
    base = getattr(settings, "SITE_URL", "https://connect.pibvp.org.br")
    path = reverse("minhas_escalas_confirmar", kwargs={"evento_id": escala.evento_id, "escala_id": escala.id})
    # Token assinado: o link só confirma esta escala, para este voluntário.
    return f"{base}{path}?t={token_de_confirmacao(escala)}"
