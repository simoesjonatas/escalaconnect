from rest_framework import serializers

from escala.models import Desistencia, Escala, Rendimento, SolicitacaoTroca
from equipe.models import MembrosEquipe

from .escala import EventoResumoSerializer


class PessoaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nome = serializers.SerializerMethodField()

    def get_nome(self, usuario):
        return usuario.get_full_name() or usuario.username


class EscalaDaEquipeSerializer(serializers.ModelSerializer):
    """Escala vista pelo líder (de qualquer voluntário da equipe)."""
    evento = EventoResumoSerializer(read_only=True)
    funcao = serializers.CharField(source='funcao.nome', read_only=True)
    equipe = serializers.CharField(source='funcao.equipe.nome', read_only=True)
    equipe_id = serializers.IntegerField(source='funcao.equipe_id', read_only=True)

    class Meta:
        model = Escala
        fields = ['id', 'evento', 'funcao', 'equipe', 'equipe_id', 'confirmada']


class ImpedimentoSerializer(serializers.ModelSerializer):
    pessoa = PessoaSerializer(source='usuario')
    escala = EscalaDaEquipeSerializer()

    class Meta:
        model = Desistencia
        fields = ['id', 'motivo', 'data_solicitacao', 'pessoa', 'escala']


class TrocaSerializer(serializers.ModelSerializer):
    pessoa = PessoaSerializer(source='solicitante')
    escala = EscalaDaEquipeSerializer(source='escala_origem')

    class Meta:
        model = SolicitacaoTroca
        fields = ['id', 'data_solicitacao', 'pessoa', 'escala']


class OfertaSerializer(serializers.ModelSerializer):
    """Voluntário que se ofereceu para uma vaga em aberto."""
    pessoa = PessoaSerializer(source='candidato')
    escala = EscalaDaEquipeSerializer()
    # Outra função em que a pessoa já serve neste evento (ex.: "Revisor · COPY"), ou nulo.
    ja_escalado_em = serializers.CharField(read_only=True, allow_null=True, default=None)

    class Meta:
        model = Rendimento
        fields = ['id', 'data_candidatura', 'pessoa', 'escala', 'ja_escalado_em']


class CandidaturaSerializer(serializers.ModelSerializer):
    pessoa = PessoaSerializer(source='usuario')
    equipe = serializers.CharField(source='equipe.nome')
    equipe_id = serializers.IntegerField()

    class Meta:
        model = MembrosEquipe
        fields = ['id', 'pessoa', 'equipe', 'equipe_id']


class VagaSerializer(EscalaDaEquipeSerializer):
    disponiveis = serializers.IntegerField(read_only=True)
    ofertas = serializers.IntegerField(read_only=True)
    # Primeiro nome de quem se ofereceu, por ordem de chegada (só na lista de vagas).
    quem_ofereceu = serializers.ListField(child=serializers.CharField(), read_only=True, default=list)

    class Meta(EscalaDaEquipeSerializer.Meta):
        fields = EscalaDaEquipeSerializer.Meta.fields + ['disponiveis', 'ofertas', 'quem_ofereceu']


class VagaAbertaSerializer(EscalaDaEquipeSerializer):
    """Vaga da equipe do voluntário; `me_ofereci` diz se ele já se ofereceu."""
    me_ofereci = serializers.BooleanField(read_only=True)

    class Meta(EscalaDaEquipeSerializer.Meta):
        fields = EscalaDaEquipeSerializer.Meta.fields + ['me_ofereci']


class CandidatoSerializer(PessoaSerializer):
    disponivel = serializers.BooleanField()
    se_ofereceu = serializers.BooleanField()
    servicos_no_mes = serializers.IntegerField()
    ja_escalado_em = serializers.CharField(allow_null=True)
    # Tem algum dia para escolher (disponibilidade ou oferta): o app só mostra o atalho "Dias" assim.
    tem_dias = serializers.BooleanField()


class EscalarSerializer(serializers.Serializer):
    usuario_id = serializers.IntegerField()
    # O líder viu que a pessoa já serve em outra função do evento e quer escalar mesmo assim.
    mesmo_evento = serializers.BooleanField(default=False)


class EscalaDoCultoSerializer(serializers.ModelSerializer):
    """Uma função no culto, vista pelo líder: quem está (ou vaga) e a situação."""
    funcao = serializers.CharField(source='funcao.nome', read_only=True)
    equipe = serializers.CharField(source='funcao.equipe.nome', read_only=True)
    pessoa = PessoaSerializer(source='usuario', allow_null=True)
    tem_impedimento = serializers.BooleanField(read_only=True)
    troca_pendente = serializers.BooleanField(read_only=True)
    # Só nas vagas (sem pessoa): quem se ofereceu e quantos membros marcaram disponibilidade.
    ofertas = serializers.SerializerMethodField()
    disponiveis = serializers.SerializerMethodField()

    class Meta:
        model = Escala
        fields = ['id', 'funcao', 'equipe', 'pessoa', 'confirmada', 'tem_impedimento', 'troca_pendente',
                  'ofertas', 'disponiveis']

    def get_ofertas(self, escala):
        # Cada pessoa vem com `ja_escalado_em` (outra função em que já serve neste evento) ou nulo.
        return [{**PessoaSerializer(p).data, 'ja_escalado_em': getattr(p, 'ja_escalado_em', None)}
                for p in getattr(escala, 'ofertas', [])]

    def get_disponiveis(self, escala):
        return getattr(escala, 'disponiveis', None)


class PedirConfirmacaoSerializer(serializers.Serializer):
    # Sem canal (versões antigas do app) = e-mail e app, como era antes.
    canal = serializers.ChoiceField(choices=['app', 'todos'], default='todos')


class PedirDisponibilidadeSerializer(serializers.Serializer):
    equipe_id = serializers.IntegerField()
    ano = serializers.IntegerField(min_value=2000, max_value=2100)
    mes = serializers.IntegerField(min_value=1, max_value=12)
    canal = serializers.ChoiceField(choices=['app', 'todos'])


class VagaDaPessoaSerializer(serializers.ModelSerializer):
    """Vaga aberta num evento que a pessoa escolheu; `se_ofereceu` se ela pediu essa vaga."""
    funcao = serializers.CharField(source='funcao.nome', read_only=True)
    equipe = serializers.CharField(source='funcao.equipe.nome', read_only=True)
    equipe_id = serializers.IntegerField(source='funcao.equipe_id', read_only=True)
    se_ofereceu = serializers.BooleanField(read_only=True)
    # Quantos outros (fora a pessoa) também podem ocupar a vaga: se ofereceram ou estão disponíveis.
    outros_querem = serializers.IntegerField(read_only=True)
    outros_disponiveis = serializers.IntegerField(read_only=True)

    class Meta:
        model = Escala
        fields = ['id', 'funcao', 'equipe', 'equipe_id', 'se_ofereceu', 'outros_querem', 'outros_disponiveis']


class EscolhaDaPessoaSerializer(serializers.Serializer):
    """Um evento que a pessoa escolheu (escala.services.escolhas_da_pessoa)."""
    evento = EventoResumoSerializer()
    culto_da_equipe = serializers.BooleanField()
    disponivel = serializers.BooleanField()
    ja_escalado_em = serializers.CharField(allow_null=True)
    vagas = VagaDaPessoaSerializer(many=True)


class MarcouDisponibilidadeSerializer(PessoaSerializer):
    """Quantas datas marcou, vagas em que quer servir e escalas no mês, na equipe."""
    marcados = serializers.IntegerField()
    ofertas = serializers.IntegerField()
    escalas = serializers.IntegerField()
