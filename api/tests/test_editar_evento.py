"""Editar e excluir evento pelo app: admin em qualquer um, líder só nos eventos da equipe dele."""
from datetime import timedelta

from django.utils import timezone

from equipe.models import Equipe
from escala.models import Escala, MensagemDoCulto
from evento.models import Evento

from .test_conta import criar_usuario
from .test_lideranca import LiderancaTestCase


class EditarEventoTests(LiderancaTestCase):
    def setUp(self):
        super().setUp()
        inicio = timezone.now() + timedelta(days=3)
        self.da_equipe = Evento.objects.create(nome='Ensaio', equipe=self.equipe, data_inicio=inicio,
                                               data_fim=inicio + timedelta(hours=2))
        self.outra = Equipe.objects.create(nome='Som')
        self.de_outra = Evento.objects.create(nome='Ensaio do som', equipe=self.outra, data_inicio=inicio,
                                              data_fim=inicio + timedelta(hours=2))
        self.admin = criar_usuario(username='admin', cpf='98765432100', is_staff=True)

    def url(self, evento):
        return f'/api/v1/eventos/{evento.pk}/'

    def test_lider_edita_o_evento_da_equipe(self):
        novo_inicio = timezone.now() + timedelta(days=5)
        resp = self.como(self.lider).patch(self.url(self.da_equipe), {
            'nome': ' Ensaio geral ', 'data_inicio': novo_inicio.isoformat(),
            'data_fim': (novo_inicio + timedelta(hours=3)).isoformat()}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.da_equipe.refresh_from_db()
        self.assertEqual(self.da_equipe.nome, 'Ensaio geral')
        self.assertEqual(self.da_equipe.data_inicio, novo_inicio)
        self.assertEqual(self.da_equipe.equipe, self.equipe)

    def test_lider_nao_mexe_em_culto_publico_nem_em_evento_de_outra_equipe(self):
        self.assertIsNone(self.evento.equipe_id)
        self.assertEqual(self.como(self.lider).patch(self.url(self.evento), {'nome': 'X'}, format='json').status_code, 403)
        self.assertEqual(self.como(self.lider).delete(self.url(self.evento)).status_code, 403)
        # Evento de outra equipe nem aparece para ele.
        self.assertEqual(self.como(self.lider).delete(self.url(self.de_outra)).status_code, 404)
        self.assertEqual(self.como(self.user).patch(self.url(self.da_equipe), {'nome': 'X'}, format='json').status_code, 403)
        self.assertTrue(Evento.objects.filter(pk=self.de_outra.pk).exists())

    def test_admin_edita_e_exclui_qualquer_evento(self):
        self.assertEqual(self.como(self.admin).patch(self.url(self.evento), {'nome': 'Culto de Natal'},
                                                     format='json').data['nome'], 'Culto de Natal')
        dados = self.como(self.admin).get(self.url(self.evento)).data
        self.assertEqual((dados['funcoes'], dados['escalados']), (1, 1))
        MensagemDoCulto.objects.create(evento=self.evento, autor=self.user, texto='oi')
        self.assertEqual(self.como(self.admin).delete(self.url(self.evento)).status_code, 204)
        self.assertFalse(Evento.objects.filter(pk=self.evento.pk).exists())
        self.assertFalse(Escala.objects.filter(pk=self.escala.pk).exists())
        self.assertFalse(MensagemDoCulto.objects.exists())

    def test_fim_antes_do_inicio_ou_nome_vazio_nao_salva(self):
        antes = (self.da_equipe.data_inicio - timedelta(hours=1)).isoformat()
        resp = self.como(self.lider).patch(self.url(self.da_equipe), {'data_fim': antes}, format='json')
        self.assertEqual((resp.status_code, str(resp.data['errors']['data_fim'])), (400, 'O fim precisa ser depois do início.'))
        self.assertEqual(self.como(self.lider).patch(self.url(self.da_equipe), {'nome': '  '},
                                                     format='json').status_code, 400)

    def test_telas_dizem_quem_pode_editar(self):
        escala = f'/api/v1/eventos/{self.da_equipe.pk}/escala/'
        self.assertTrue(self.como(self.lider).get(escala).data['pode_editar'])
        self.assertFalse(self.como(self.user).get(escala).data['pode_editar'])
        self.assertFalse(self.como(self.lider).get(f'/api/v1/eventos/{self.evento.pk}/escala/').data['pode_editar'])
        self.assertFalse(self.como(self.lider).get(f'/api/v1/lider/cultos/{self.evento.pk}/').data['pode_editar'])
        self.assertTrue(self.como(self.admin).get(f'/api/v1/lider/cultos/{self.evento.pk}/').data['pode_editar'])
