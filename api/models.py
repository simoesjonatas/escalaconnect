from django.conf import settings
from django.db import models


class Device(models.Model):
    """Aparelho com o app instalado, para onde vão as notificações push de um usuário."""
    PLATAFORMAS = [('android', 'Android'), ('ios', 'iOS')]

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='devices')
    expo_token = models.CharField(max_length=255, unique=True)
    plataforma = models.CharField(max_length=10, choices=PLATAFORMAS)
    nome_aparelho = models.CharField(max_length=100, blank=True)
    app_versao = models.CharField(max_length=30, blank=True)
    # Desativado no logout ou quando a Expo informa que o token não existe mais.
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    ultimo_uso = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=['usuario', 'ativo'])]

    def __str__(self):
        return f"{self.usuario} - {self.nome_aparelho or self.plataforma}"


class Aviso(models.Model):
    """Notificação guardada para a caixa de avisos do app (o sino do Início).

    Criada a cada notificar_push, mesmo para quem não recebe push (sem aparelho ou
    com a permissão negada). Apagada depois de 60 dias (api.tasks.limpar_avisos_antigos).
    """
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='avisos')
    titulo = models.CharField(max_length=120)
    corpo = models.CharField(max_length=255)
    # Mesmo `tipo` do payload do push: diz qual tela o app abre ao tocar.
    tipo = models.CharField(max_length=40)
    purpose = models.CharField(max_length=40)
    escala = models.ForeignKey('escala.Escala', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # Aviso de um comunicado: tocar abre o texto inteiro.
    comunicado = models.ForeignKey('api.Comunicado', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    criado_em = models.DateTimeField(auto_now_add=True)
    lido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-criado_em']
        indexes = [models.Index(fields=['usuario', 'lido_em'])]

    def __str__(self):
        return f"{self.usuario} - {self.titulo}"


class Novidade(models.Model):
    """O que mudou no app e no site, em linguagem simples ("Novidades" no app e no site).

    Cadastrada pelo admin. `publico` separa o que só interessa a quem lidera.
    """
    PUBLICO_TODOS, PUBLICO_LIDERES = 'todos', 'lideres'
    PUBLICOS = [(PUBLICO_TODOS, 'Todos'), (PUBLICO_LIDERES, 'Só líderes')]

    titulo = models.CharField(max_length=120)
    texto = models.TextField(help_text='Uma ou duas frases: o que mudou e onde encontrar.')
    data = models.DateField(help_text='Dia em que a novidade chegou (ordena a lista).')
    publico = models.CharField(max_length=10, choices=PUBLICOS, default=PUBLICO_TODOS)
    publicada = models.BooleanField(default=True, help_text='Desmarque para esconder sem apagar.')
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-data', '-pk']

    def __str__(self):
        return f"{self.data:%d/%m/%Y} · {self.titulo}"


class LeituraDeNovidades(models.Model):
    """Até qual novidade a pessoa já viu: as mais novas aparecem como "novas" no app e no site."""
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='leitura_de_novidades')
    ultima_vista = models.PositiveIntegerField(default=0, help_text='Maior id de Novidade já vista.')
    atualizada_em = models.DateTimeField(auto_now=True)


class Comunicado(models.Model):
    """Mensagem do líder para a equipe ou do admin para todos (ou só para os líderes).

    Vai por push e fica no sino do app; quem não tem o app recebe por e-mail (api/comunicados.py).
    """
    PARA_EQUIPE, PARA_TODOS, PARA_LIDERES = 'equipe', 'todos', 'lideres'
    DESTINOS = [(PARA_EQUIPE, 'Equipe'), (PARA_TODOS, 'Todos do app'), (PARA_LIDERES, 'Só líderes')]
    TAMANHO_MAXIMO = 1000

    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                              related_name='comunicados_enviados')
    para = models.CharField(max_length=10, choices=DESTINOS)
    equipe = models.ForeignKey('equipe.Equipe', on_delete=models.CASCADE, null=True, blank=True,
                               related_name='comunicados')
    titulo = models.CharField(max_length=120)
    texto = models.TextField(max_length=TAMANHO_MAXIMO)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em']

    def __str__(self):
        return f"{self.criado_em:%d/%m/%Y} · {self.titulo}"


class DestinatarioDoComunicado(models.Model):
    """Quem recebeu o comunicado, se foi por e-mail (sem o app) e quando abriu no app."""
    comunicado = models.ForeignKey(Comunicado, on_delete=models.CASCADE, related_name='destinatarios')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='comunicados')
    por_email = models.BooleanField(default=False)
    lido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('comunicado', 'usuario')
