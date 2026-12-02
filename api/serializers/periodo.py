from rest_framework import serializers


class PeriodoSerializer(serializers.Serializer):
    """Disponibilidade ou indisponibilidade do voluntário (mesma forma nos dois models)."""
    id = serializers.IntegerField(read_only=True)
    data_inicio = serializers.DateTimeField()
    data_fim = serializers.DateTimeField()
    evento_id = serializers.IntegerField(read_only=True)
    evento = serializers.CharField(source='evento.nome', read_only=True, default=None)
    # Só disponibilidade: equipes para as quais vale. Vazio = todas (indisponibilidade: sempre vazio).
    equipes = serializers.SerializerMethodField()
    equipe_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), write_only=True, required=False)

    def get_equipes(self, periodo):
        if not hasattr(periodo, 'equipes'):
            return []
        return [{'id': e.pk, 'nome': e.nome} for e in sorted(periodo.equipes.all(), key=lambda e: e.nome)]


class PorEventoSerializer(serializers.Serializer):
    evento_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False)
    # Para quais equipes vale (só disponibilidade). Sem o campo, ou com todas, vale para todas.
    equipe_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False)
