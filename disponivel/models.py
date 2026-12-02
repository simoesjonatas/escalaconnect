from django.db import models
from django.db.models import Exists, OuterRef
from django.conf import settings
from evento.models import Evento


class DisponivelQuerySet(models.QuerySet):
    """Disponibilidade sem equipe escolhida vale para todas as equipes da pessoa (era assim antes da
    escolha existir, e é o que o app 1.0.0 continua mandando). Com equipes escolhidas, só para elas."""

    def para_equipes(self, equipes):
        """As que valem para alguma das `equipes` (ids, instâncias ou queryset)."""
        ligacoes = Disponivel.equipes.through.objects.filter(disponivel_id=OuterRef('pk'))
        return self.filter(~Exists(ligacoes) | Exists(ligacoes.filter(equipe__in=equipes)))

    def para_equipe(self, equipe):
        return self.para_equipes([equipe])


class Disponivel(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    evento = models.ForeignKey(Evento, on_delete=models.CASCADE, null=True, blank=True)
    data_inicio = models.DateTimeField()
    data_fim = models.DateTimeField()
    # Vazio = todas as equipes da pessoa (inclusive as que ela entrar depois).
    equipes = models.ManyToManyField('equipe.Equipe', blank=True, related_name='disponibilidades')
    data_cadastro = models.DateTimeField(auto_now_add=True)
    data_atualizacao = models.DateTimeField(auto_now=True)

    objects = DisponivelQuerySet.as_manager()

    class Meta:
        indexes = [
            models.Index(fields=['usuario', 'data_inicio', 'data_fim']),
        ]

    def __str__(self):
        return f"{self.usuario.username} disponível de {self.data_inicio} até {self.data_fim}"
