from django.db import models
from django.conf import settings
from django.utils import timezone
from django.utils.formats import date_format


class EventoQuerySet(models.QuerySet):
    def visiveis_para(self, user):
        """
        Restringe os eventos ao que o usuário pode enxergar:
        - eventos públicos (sem equipe) aparecem para todos;
        - eventos vinculados a uma equipe aparecem apenas para membros aprovados,
          liderança dessa equipe e para admin (staff/superuser).
        """
        if not getattr(user, 'is_authenticated', False):
            return self.filter(equipe__isnull=True)
        if user.is_superuser or user.is_staff:
            return self
        from equipe.models import MembrosEquipe, Lideranca
        equipe_ids = set(
            MembrosEquipe.objects.filter(usuario=user, aprovado=True)
            .values_list('equipe_id', flat=True)
        )
        equipe_ids |= set(
            Lideranca.objects.filter(usuario=user).values_list('equipe_id', flat=True)
        )
        return self.filter(
            models.Q(equipe__isnull=True) | models.Q(equipe_id__in=equipe_ids)
        )


class Evento(models.Model):
    nome = models.CharField(max_length=255)
    data_inicio = models.DateTimeField()
    data_fim = models.DateTimeField()
    observacao = models.TextField(null=True, blank=True)
    equipe = models.ForeignKey(
        'equipe.Equipe',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='eventos',
        help_text="Deixe em branco para um evento público. Se selecionar uma equipe, "
                  "o evento fica visível apenas para os integrantes dela.",
    )

    # O admin bloqueia o chat do culto: as conversas ficam só para leitura até desbloquear.
    chat_bloqueado = models.BooleanField(default=False)

    objects = EventoQuerySet.as_manager()

    def __str__(self):
        return f"{self.nome} ({self.data_inicio} - {self.data_fim})"
    
    def data_inicio_com_dia_da_semana(self):
        """
        Retorna a data de início do evento incluindo o nome do dia da semana.
        """
        # Formatando a data para incluir o dia da semana em português
        return date_format(timezone.localtime(self.data_inicio), format="l, d F Y", use_l10n=True)
    def has_issues(self):
        """
        Verifica se há solicitações de troca não aprovadas ou desistências não aprovadas
        em qualquer escala deste evento.
        """
        from escala.models import Escala  # Import here to avoid circular dependency
        escalas = Escala.objects.filter(evento=self)
        for escala in escalas:
            if escala.has_solicitacao_troca_aberta() or escala.has_impedimento():
                return True
        return False

    def pode_ser_gerenciada_por(self, user):
        """
        Define quem pode editar/excluir este evento:
        - admin (staff/superuser) sempre pode;
        - eventos públicos: apenas admin (um líder não edita evento global);
        - eventos de equipe: a liderança daquela equipe.
        """
        if user.is_superuser or user.is_staff:
            return True
        if self.equipe_id is None:
            return False
        from equipe.models import Lideranca
        return Lideranca.objects.filter(usuario=user, equipe_id=self.equipe_id).exists()


class Disponibilidade(models.Model):
    evento = models.ForeignKey(Evento, on_delete=models.CASCADE)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    
    def __str__(self):
        return f"Usuário: {self.usuario} - Evento: {self.evento}"

class Notification(models.Model):
    CHANNEL_EMAIL = "email"
    CHANNEL_WPP = "whatsapp"
    CHANNEL_TG = "telegram"
    CHANNEL_PUSH = "push"  # notificação no app mobile
    CHANNEL_CHOICES = [
        (CHANNEL_EMAIL, "Email"),
        (CHANNEL_WPP, "WhatsApp"),
        (CHANNEL_TG, "Telegram"),
        (CHANNEL_PUSH, "Push (app)"),
    ]

    PURPOSE_CONFIRM = "confirmacao_escala"
    PURPOSE_REMINDER = "lembrete_escala"
    PURPOSE_AVAILABILITY = "availability_reminder"
    PURPOSE_ASSIGNED = "escalado"
    PURPOSE_SWAP_APPROVED = "troca_aprovada"
    PURPOSE_WITHDRAWAL_APPROVED = "desistencia_aprovada"
    PURPOSE_MEMBER_APPROVED = "membro_aprovado"
    PURPOSE_EVENT_SOON = "evento_proximo"
    PURPOSE_CONFIRM_EVE = "confirmacao_vespera"
    PURPOSE_CONFIRM_AHEAD = "confirmacao_antecipada"
    PURPOSE_DAY_REMINDER = "lembrete_do_dia"
    PURPOSE_REQUEST_DECLINED = "pedido_recusado"
    PURPOSE_LEADER_PENDING = "pendencia_lider"
    PURPOSE_OFFER_DECLINED = "oferta_recusada"
    PURPOSE_LEADER_OFFER = "oferta_lider"
    PURPOSE_LEADER_VACANCY = "vaga_lider"
    PURPOSE_REPLACED = "substituido"
    PURPOSE_FIXED_ASSIGNED = "escala_fixa"
    PURPOSE_FIXED_CHANGED = "escala_fixa_mudou"
    PURPOSE_CHAT = "chat_culto"
    PURPOSE_CHAT_MENTION = "chat_mencao"
    PURPOSE_CHAT_REPLY = "chat_resposta"
    PURPOSE_COMUNICADO = "comunicado"
    PURPOSE_REMOVED = "tirado_da_escala"

    PURPOSE_CHOICES = [
        (PURPOSE_CONFIRM, "Confirmação de Escala"),
        (PURPOSE_AVAILABILITY, "Lembrar disponibilidades"),
        (PURPOSE_REMINDER, "Lembrete de Escala"),
        (PURPOSE_ASSIGNED, "Escalado"),
        (PURPOSE_SWAP_APPROVED, "Troca aprovada"),
        (PURPOSE_WITHDRAWAL_APPROVED, "Desistência aprovada"),
        (PURPOSE_MEMBER_APPROVED, "Entrada na equipe aprovada"),
        (PURPOSE_EVENT_SOON, "Evento começa em breve"),
        (PURPOSE_CONFIRM_EVE, "Pedido de confirmação na véspera"),
        (PURPOSE_CONFIRM_AHEAD, "Pedido de confirmação dias antes (e-mail, sem o app)"),
        (PURPOSE_DAY_REMINDER, "Lembrete da escala (véspera ou dia)"),
        (PURPOSE_REQUEST_DECLINED, "Pedido de impedimento/troca recusado"),
        (PURPOSE_LEADER_PENDING, "Pendência para o líder"),
        (PURPOSE_OFFER_DECLINED, "Oferta para vaga não aceita"),
        (PURPOSE_LEADER_OFFER, "Ofertas para vagas (líder, agrupadas por culto)"),
        (PURPOSE_LEADER_VACANCY, "Vagas abertas perto do culto (líder: 5 e 3 dias antes e véspera)"),
        (PURPOSE_REPLACED, "Substituído pelo líder (ainda não tinha confirmado)"),
        (PURPOSE_FIXED_ASSIGNED, "Escala fixa preenchida (resumo)"),
        (PURPOSE_FIXED_CHANGED, "Escala fixa mudou (saiu de cultos)"),
        (PURPOSE_CHAT, "Mensagens novas no chat do culto (agrupadas)"),
        (PURPOSE_CHAT_MENTION, "Marcado com @ no chat do culto"),
        (PURPOSE_CHAT_REPLY, "Mensagem respondida no chat do culto"),
        (PURPOSE_COMUNICADO, "Comunicado do líder ou da administração"),
        (PURPOSE_REMOVED, "Tirado da escala pela liderança (vaga aberta ou função excluída)"),
    ]

    escala = models.ForeignKey("escala.Escala", on_delete=models.CASCADE, related_name="notifications", null=True, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default=CHANNEL_EMAIL)
    purpose = models.CharField(max_length=40, choices=PURPOSE_CHOICES, default=PURPOSE_CONFIRM)

    total_attempts = models.PositiveIntegerField(default=0)
    success_count = models.PositiveIntegerField(default=0)
    last_status = models.CharField(max_length=20, blank=True)  # 'queued' | 'sent' | 'error' | skipped
    last_error = models.TextField(blank=True)
    last_response = models.TextField(blank=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("escala", "usuario", "channel", "purpose")  # 1 registro “acompanhamento” por combinação

class NotificationAttempt(models.Model):
    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="attempts")
    status = models.CharField(max_length=20)  # 'queued' | 'sent' | 'error'
    error_message = models.TextField(blank=True)
    response_metadata = models.JSONField(null=True, blank=True)  # opcional: headers/ids do provedor
    created_at = models.DateTimeField(auto_now_add=True)
