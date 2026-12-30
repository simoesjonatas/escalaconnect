"""Painel do líder no app, push para o líder, Recusar no site e link de agenda (.ics)."""
from datetime import datetime, timedelta

from django.core import mail
from django.urls import reverse
from django.utils import timezone

from api.models import Device
from disponivel.models import Disponivel
from equipe.models import Equipe, Lideranca, MembrosEquipe
from escala.models import Desistencia, Escala, Funcao, Rendimento, SolicitacaoTroca
from evento.models import Evento

from .test_conta import criar_usuario
from .test_push import OUTRO_TOKEN, PushTestCase

TOKEN_LIDER = 'ExponentPushToken[cccccccccccccccccccccc]'


class LiderancaTestCase(PushTestCase):
    """Base: `self.user` (com app) escalado na Recepção, `self.lider` (com app) liderando a Recepção."""

    def setUp(self):
        super().setUp()
        MembrosEquipe.objects.create(usuario=self.user, equipe=self.equipe, aprovado=True)
        self.lider = criar_usuario(username='lider', cpf='39053344705', first_name='Ana', last_name='Líder')
        Lideranca.objects.create(usuario=self.lider, equipe=self.equipe)
        Device.objects.create(usuario=self.lider, expo_token=TOKEN_LIDER, plataforma='android')
        self.user.first_name, self.user.last_name = 'Maria', 'Silva'
        self.user.save()
        self.post.reset_mock()

    def enviadas_para(self, token):
        return [(m['title'], m['body']) for m in self.mensagens() if m['to'] == token]

    def como(self, usuario):
        self.autenticar(usuario)
        return self.client

    def acao(self, rota, pk, acao, usuario=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.como(usuario or self.lider).post(f'/api/v1/lider/{rota}/{pk}/{acao}/')


class PushParaOLiderTests(LiderancaTestCase):
    def test_impedimento_pelo_app_avisa_o_lider(self):
        self.autenticar(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f'/api/v1/escalas/{self.escala.pk}/impedimento/', {'motivo': 'Viagem'}, format='json')
        ((titulo, corpo),) = self.enviadas_para(TOKEN_LIDER)
        self.assertEqual(titulo, 'Impedimento na escala')
        self.assertTrue(corpo.startswith('Maria Silva · '))
        self.assertTrue(corpo.endswith(' · Porta'))
        (msg,) = [m for m in self.mensagens() if m['to'] == TOKEN_LIDER]
        self.assertEqual(msg['data']['tipo'], 'pendencia_lider')  # o app abre a aba Liderança

    def test_troca_e_candidatura_avisam_o_lider(self):
        with self.captureOnCommitCallbacks(execute=True):
            SolicitacaoTroca.objects.create(
                escala_origem=self.escala, solicitante=self.user, tipo_solicitacao='desistencia',
                data_solicitacao=timezone.now())
            novato = criar_usuario(username='joao', cpf='11144477735', first_name='João')
            MembrosEquipe.objects.create(usuario=novato, equipe=self.equipe)
        self.assertEqual(
            [titulo for titulo, _ in self.enviadas_para(TOKEN_LIDER)], ['Pedido de troca', 'Nova candidatura'])
        self.assertIn(('Nova candidatura', 'João quer entrar na equipe Recepção'), self.enviadas_para(TOKEN_LIDER))

    def test_lider_que_pede_nao_avisa_a_si_mesmo(self):
        escala = Escala.objects.create(usuario=self.lider, funcao=self.funcao, evento=self.evento)
        self.post.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            Desistencia.objects.create(escala=escala, usuario=self.lider, motivo='Viagem')
        self.assertEqual(self.enviadas_para(TOKEN_LIDER), [])

    def test_membro_incluido_ja_aprovado_nao_avisa(self):
        with self.captureOnCommitCallbacks(execute=True):
            MembrosEquipe.objects.create(
                usuario=criar_usuario(username='joao', cpf='11144477735'), equipe=self.equipe, aprovado=True)
        self.assertEqual(self.enviadas_para(TOKEN_LIDER), [])


class PendenciasTests(LiderancaTestCase):
    def setUp(self):
        super().setUp()
        self.desistencia = Desistencia.objects.create(escala=self.escala, usuario=self.user, motivo='Viagem')
        self.novato = criar_usuario(username='joao', cpf='11144477735')
        self.candidatura = MembrosEquipe.objects.create(usuario=self.novato, equipe=self.equipe)
        self.post.reset_mock()

    def test_lista_pendencias_e_contagem_na_home(self):
        resp = self.como(self.lider).get('/api/v1/lider/pendencias/')
        self.assertEqual(resp.status_code, 200)
        (impedimento,) = resp.data['impedimentos']
        self.assertEqual((impedimento['motivo'], impedimento['pessoa']['nome']), ('Viagem', 'Maria Silva'))
        self.assertEqual(impedimento['escala']['funcao'], 'Porta')
        self.assertEqual(resp.data['trocas'], [])
        self.assertEqual(resp.data['candidaturas'][0]['equipe'], 'Recepção')
        self.assertEqual(self.client.get('/api/v1/home/').data['pendencias_lider'], 2)
        self.assertTrue(self.client.get('/api/v1/me/').data['lider'])

    def test_recusar_impedimento_mantem_escalado_e_avisa(self):
        resp = self.acao('impedimentos', self.desistencia.pk, 'recusar')
        self.assertEqual(resp.status_code, 204)
        self.escala.refresh_from_db()
        self.assertEqual(self.escala.usuario, self.user)
        self.assertFalse(Desistencia.objects.exists())
        ((titulo, corpo),) = self.enviadas_para(self.device.expo_token)
        self.assertEqual(titulo, 'Você continua escalado')
        self.assertIn('A liderança não aprovou o pedido', corpo)

    def test_aprovar_impedimento_libera_a_vaga(self):
        resp = self.acao('impedimentos', self.desistencia.pk, 'aprovar')
        self.assertEqual(resp.data, {'vaga_id': self.escala.pk})
        self.escala.refresh_from_db()
        self.assertIsNone(self.escala.usuario)
        self.assertEqual([t for t, _ in self.enviadas_para(self.device.expo_token)], ['Impedimento aceito'])
        # Já resolvido: não aparece mais e não pode ser recusado.
        self.assertEqual(self.acao('impedimentos', self.desistencia.pk, 'recusar').status_code, 404)

    def test_trocas(self):
        troca = SolicitacaoTroca.objects.create(
            escala_origem=self.escala, solicitante=self.user, tipo_solicitacao='desistencia',
            data_solicitacao=timezone.now())
        self.post.reset_mock()
        self.assertEqual(self.acao('trocas', troca.pk, 'recusar').status_code, 204)
        self.escala.refresh_from_db()
        self.assertEqual(self.escala.usuario, self.user)
        self.assertEqual([t for t, _ in self.enviadas_para(self.device.expo_token)], ['Você continua escalado'])

        troca = SolicitacaoTroca.objects.create(
            escala_origem=self.escala, solicitante=self.user, tipo_solicitacao='desistencia',
            data_solicitacao=timezone.now())
        self.assertEqual(self.acao('trocas', troca.pk, 'aprovar').data, {'vaga_id': self.escala.pk})
        troca.refresh_from_db()
        self.assertEqual((troca.aprovada, troca.lider_aprovador), (True, self.lider))

    def test_candidaturas(self):
        Device.objects.create(usuario=self.novato, expo_token=OUTRO_TOKEN, plataforma='ios')
        self.assertEqual(self.acao('candidaturas', self.candidatura.pk, 'aprovar').status_code, 204)
        self.candidatura.refresh_from_db()
        self.assertTrue(self.candidatura.aprovado)
        self.assertEqual(
            self.enviadas_para(OUTRO_TOKEN), [('Boas-vindas à equipe! 🙌', 'Agora você faz parte da equipe Recepção')])

        outra = MembrosEquipe.objects.create(
            usuario=criar_usuario(username='pedro', cpf='12345678909'), equipe=self.equipe)
        self.assertEqual(self.acao('candidaturas', outra.pk, 'recusar').status_code, 204)
        self.assertFalse(MembrosEquipe.objects.filter(pk=outra.pk).exists())

    def test_lider_de_outra_equipe_e_voluntario_nao_acessam(self):
        outra_equipe = Equipe.objects.create(nome='Louvor')
        lider_de_fora = criar_usuario(username='pedro', cpf='12345678909')
        Lideranca.objects.create(usuario=lider_de_fora, equipe=outra_equipe)

        resp = self.como(lider_de_fora).get('/api/v1/lider/pendencias/')
        self.assertEqual(resp.data, {'impedimentos': [], 'trocas': [], 'ofertas': [], 'candidaturas': []})
        for rota, pk in (('impedimentos', self.desistencia.pk), ('candidaturas', self.candidatura.pk)):
            for acao in ('aprovar', 'recusar'):
                self.assertEqual(self.acao(rota, pk, acao, usuario=lider_de_fora).status_code, 404)

        self.como(self.user)
        for url in ('/api/v1/lider/pendencias/', '/api/v1/lider/vagas/', f'/api/v1/lider/vagas/{self.escala.pk}/'):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.acao('impedimentos', self.desistencia.pk, 'aprovar', usuario=self.user).status_code, 403)
        self.assertFalse(self.client.get('/api/v1/me/').data['lider'])
        self.assertEqual(self.client.get('/api/v1/home/').data['pendencias_lider'], 0)
        self.escala.refresh_from_db()
        self.assertEqual(self.escala.usuario, self.user)


class RecusarPeloSiteTests(LiderancaTestCase):
    def test_botao_recusar_impedimento_e_troca(self):
        desistencia = Desistencia.objects.create(escala=self.escala, usuario=self.user, motivo='Viagem')
        self.client.force_login(self.lider)
        resp = self.client.get(reverse('detalhes_desistencia_escala', args=[self.escala.pk]))
        self.assertContains(resp, reverse('recusar_desistencia', args=[desistencia.pk]))
        self.post.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('recusar_desistencia', args=[desistencia.pk]))
        self.assertFalse(Desistencia.objects.exists())
        self.assertEqual([t for t, _ in self.enviadas_para(self.device.expo_token)], ['Você continua escalado'])

        troca = SolicitacaoTroca.objects.create(
            escala_origem=self.escala, solicitante=self.user, tipo_solicitacao='desistencia',
            data_solicitacao=timezone.now())
        resp = self.client.get(reverse('detalhes_solicitacao_troca', args=[troca.pk]))
        self.assertContains(resp, reverse('recusar_solicitacao_troca', args=[troca.pk]))
        self.client.post(reverse('recusar_solicitacao_troca', args=[troca.pk]))
        self.assertFalse(SolicitacaoTroca.objects.exists())
        self.escala.refresh_from_db()
        self.assertEqual(self.escala.usuario, self.user)

    def test_voluntario_nao_recusa(self):
        desistencia = Desistencia.objects.create(escala=self.escala, usuario=self.user, motivo='Viagem')
        self.client.force_login(self.user)
        self.client.post(reverse('recusar_desistencia', args=[desistencia.pk]))
        self.assertTrue(Desistencia.objects.exists())


class VagasTestCase(LiderancaTestCase):
    """Base: uma vaga no culto de Maria e outra na quarta; João disponível e Pedro sem disponibilidade."""

    def setUp(self):
        super().setUp()
        self.vaga = Escala.objects.create(funcao=self.funcao, evento=self.evento)
        self.outro_evento = Evento.objects.create(
            nome='Culto de Quarta', data_inicio=self.evento.data_inicio + timedelta(days=1),
            data_fim=self.evento.data_fim + timedelta(days=1))
        self.vaga_quarta = Escala.objects.create(funcao=self.funcao, evento=self.outro_evento)
        self.disponivel = criar_usuario(username='joao', cpf='11144477735', first_name='João')
        self.sem_disp = criar_usuario(username='pedro', cpf='12345678909', first_name='Pedro')
        for pessoa in (self.disponivel, self.sem_disp):
            MembrosEquipe.objects.create(usuario=pessoa, equipe=self.equipe, aprovado=True)
        Disponivel.objects.create(
            usuario=self.disponivel, evento=self.evento,
            data_inicio=self.evento.data_inicio, data_fim=self.evento.data_fim)
        self.post.reset_mock()


class VagasTests(VagasTestCase):
    def test_lista_e_detalhe_com_disponiveis_primeiro(self):
        resp = self.como(self.lider).get('/api/v1/lider/vagas/')
        self.assertEqual([(v['id'], v['disponiveis']) for v in resp.data], [(self.vaga.pk, 1), (self.vaga_quarta.pk, 0)])

        resp = self.client.get(f'/api/v1/lider/vagas/{self.vaga.pk}/')
        candidatos = [(c['nome'], c['disponivel'], c['ja_escalado_em']) for c in resp.data['candidatos']]
        # Maria já está escalada neste evento: aparece por último, com o aviso de onde serve.
        self.assertEqual(candidatos, [('João', True, None), ('Pedro', False, None),
                                      ('Maria Silva', False, 'Porta · Recepção')])
        self.assertEqual(resp.data['vaga']['disponiveis'], 1)

    def test_escalar_avisa_a_pessoa(self):
        Device.objects.create(usuario=self.disponivel, expo_token=OUTRO_TOKEN, plataforma='ios')
        self.autenticar(self.lider)
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(
                f'/api/v1/lider/vagas/{self.vaga.pk}/escalar/', {'usuario_id': self.disponivel.pk}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.vaga.refresh_from_db()
        self.assertEqual(self.vaga.usuario, self.disponivel)
        self.assertEqual([t for t, _ in self.enviadas_para(OUTRO_TOKEN)], ['Você foi escalado 🙌'])
        # A vaga saiu da lista; depois que João confirma, não aceita outra pessoa.
        self.assertNotIn(self.vaga.pk, [v['id'] for v in self.client.get('/api/v1/lider/vagas/').data])
        self.vaga.confirmada = True
        self.vaga.save()
        resp = self.client.post(
            f'/api/v1/lider/vagas/{self.vaga.pk}/escalar/', {'usuario_id': self.sem_disp.pk}, format='json')
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'ja_confirmada'))

    def test_evento_ja_comecado_ainda_aceita_ate_terminar(self):
        """Como a tela do culto: o líder completa a escala durante o evento (ex.: COPY DIÁRIA, 12h às 22h)."""
        agora = timezone.now()
        self.evento.data_inicio, self.evento.data_fim = agora - timedelta(hours=4), agora + timedelta(hours=6)
        self.evento.save()
        self.autenticar(self.lider)
        self.assertEqual(self.client.get(f'/api/v1/lider/vagas/{self.vaga.pk}/').status_code, 200)
        self.assertIn(self.vaga.pk, [v['id'] for v in self.client.get('/api/v1/lider/vagas/').data])
        oferta = Rendimento.objects.create(escala=self.vaga, candidato=self.sem_disp, aprovada=False)
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(f'/api/v1/lider/ofertas/{oferta.pk}/aprovar/')
        self.assertEqual(resp.status_code, 204)
        self.vaga.refresh_from_db()
        self.assertEqual(self.vaga.usuario, self.sem_disp)

        # Depois que o evento termina, não.
        self.vaga.usuario = None
        self.vaga.save()
        self.evento.data_fim = agora - timedelta(minutes=1)
        self.evento.save()
        self.assertEqual(self.client.get(f'/api/v1/lider/vagas/{self.vaga.pk}/').status_code, 404)
        resp = self.client.post(
            f'/api/v1/lider/vagas/{self.vaga.pk}/escalar/', {'usuario_id': self.disponivel.pk}, format='json')
        self.assertEqual(resp.status_code, 404)

    def test_escalar_em_evento_comecado_pelo_detalhe(self):
        agora = timezone.now()
        self.evento.data_inicio, self.evento.data_fim = agora - timedelta(hours=1), agora + timedelta(hours=1)
        self.evento.save()
        resp = self.como(self.lider).post(
            f'/api/v1/lider/vagas/{self.vaga.pk}/escalar/', {'usuario_id': self.disponivel.pk}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.vaga.refresh_from_db()
        self.assertEqual(self.vaga.usuario, self.disponivel)

    def test_fila_fora_do_ar_nao_derruba_a_acao(self):
        """O push sai depois do commit; se o Redis estiver fora, escalar continua respondendo certo."""
        from unittest import mock
        Device.objects.create(usuario=self.disponivel, expo_token=OUTRO_TOKEN, plataforma='ios')
        with mock.patch('api.tasks.enviar_push_task.delay', side_effect=ConnectionError('redis')), \
                self.captureOnCommitCallbacks(execute=True):
            resp = self.como(self.lider).post(
                f'/api/v1/lider/vagas/{self.vaga.pk}/escalar/', {'usuario_id': self.disponivel.pk}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.vaga.refresh_from_db()
        self.assertEqual(self.vaga.usuario, self.disponivel)

    def test_nao_escala_quem_nao_e_membro_nem_quem_ja_serve_no_evento(self):
        self.autenticar(self.lider)
        de_fora = criar_usuario(username='ze', cpf='98765432100')
        resp = self.client.post(f'/api/v1/lider/vagas/{self.vaga.pk}/escalar/', {'usuario_id': de_fora.pk}, format='json')
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'nao_membro'))
        resp = self.client.post(f'/api/v1/lider/vagas/{self.vaga.pk}/escalar/', {'usuario_id': self.user.pk}, format='json')
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'ja_escalado'))
        self.assertIn('Porta · Recepção', resp.data['detail'])
        self.vaga.refresh_from_db()
        self.assertIsNone(self.vaga.usuario)

    def test_escala_quem_ja_serve_no_evento_se_o_lider_confirmar(self):
        resp = self.como(self.lider).post(f'/api/v1/lider/vagas/{self.vaga.pk}/escalar/',
                                          {'usuario_id': self.user.pk, 'mesmo_evento': True}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.vaga.refresh_from_db()
        self.assertEqual(self.vaga.usuario, self.user)

    def test_oferta_de_quem_ja_serve_no_evento_avisa_e_aprova_com_confirmacao(self):
        oferta = Rendimento.objects.create(escala=self.vaga, candidato=self.user)
        escalas = self.como(self.lider).get(f'/api/v1/lider/cultos/{self.evento.pk}/').data['escalas']
        (vaga,) = [e for e in escalas if e['id'] == self.vaga.pk]
        self.assertEqual(vaga['ofertas'], [{'id': self.user.pk, 'nome': 'Maria Silva', 'ja_escalado_em': 'Porta · Recepção'}])
        (pendente,) = self.como(self.lider).get('/api/v1/lider/pendencias/').data['ofertas']
        self.assertEqual(pendente['ja_escalado_em'], 'Porta · Recepção')
        resp = self.client.post(f'/api/v1/lider/ofertas/{oferta.pk}/aprovar/')
        self.assertEqual(resp.data['code'], 'ja_escalado')
        resp = self.client.post(f'/api/v1/lider/ofertas/{oferta.pk}/aprovar/', {'mesmo_evento': True}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.vaga.refresh_from_db()
        self.assertEqual(self.vaga.usuario, self.user)


class SubstitutoAntesDeAprovarTests(VagasTestCase):
    """Escala de Maria com impedimento: o líder vê quem pode substituir e aprova escalando alguém."""

    def setUp(self):
        super().setUp()
        self.vaga.delete()  # no culto, só a escala de Maria
        self.impedimento = Desistencia.objects.create(escala=self.escala, usuario=self.user, motivo='Viagem')
        self.post.reset_mock()

    def test_detalhe_mostra_o_pedido_e_quem_pode_substituir(self):
        resp = self.como(self.lider).get(f'/api/v1/lider/vagas/{self.escala.pk}/')
        self.assertEqual(resp.data['pedido'], {
            'tipo': 'impedimentos', 'id': self.impedimento.pk,
            'pessoa': {'id': self.user.pk, 'nome': 'Maria Silva'}, 'motivo': 'Viagem'})
        self.assertEqual([c['nome'] for c in resp.data['candidatos']], ['João', 'Pedro'])
        self.assertEqual(resp.data['vaga']['disponiveis'], 1)
        # Não vira vaga na lista enquanto o pedido não é aprovado.
        self.assertNotIn(self.escala.pk, [v['id'] for v in self.client.get('/api/v1/lider/vagas/').data])

    def test_escalar_aprova_o_impedimento_e_coloca_o_substituto(self):
        Device.objects.create(usuario=self.disponivel, expo_token=OUTRO_TOKEN, plataforma='ios')
        self.autenticar(self.lider)
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(
                f'/api/v1/lider/vagas/{self.escala.pk}/escalar/', {'usuario_id': self.disponivel.pk}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.escala.refresh_from_db()
        self.impedimento.refresh_from_db()
        self.assertEqual((self.escala.usuario, self.escala.confirmada), (self.disponivel, False))
        self.assertTrue(self.impedimento.aprovada)
        self.assertEqual([t for t, _ in self.enviadas_para(self.device.expo_token)], ['Impedimento aceito'])
        self.assertEqual([t for t, _ in self.enviadas_para(OUTRO_TOKEN)], ['Você foi escalado 🙌'])

    def test_troca_tambem(self):
        self.impedimento.delete()
        troca = SolicitacaoTroca.objects.create(
            escala_origem=self.escala, solicitante=self.user, tipo_solicitacao='desistencia',
            data_solicitacao=timezone.now())
        resp = self.como(self.lider).get(f'/api/v1/lider/vagas/{self.escala.pk}/')
        self.assertEqual((resp.data['pedido']['tipo'], resp.data['pedido']['motivo']), ('trocas', None))
        resp = self.client.post(
            f'/api/v1/lider/vagas/{self.escala.pk}/escalar/', {'usuario_id': self.sem_disp.pk}, format='json')
        self.assertEqual(resp.status_code, 204)
        troca.refresh_from_db()
        self.escala.refresh_from_db()
        self.assertEqual((troca.aprovada, troca.lider_aprovador, self.escala.usuario), (True, self.lider, self.sem_disp))

    def test_se_nao_der_para_escalar_o_pedido_continua(self):
        de_fora = criar_usuario(username='ze', cpf='98765432100')
        self.autenticar(self.lider)
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(
                f'/api/v1/lider/vagas/{self.escala.pk}/escalar/', {'usuario_id': de_fora.pk}, format='json')
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'nao_membro'))
        self.escala.refresh_from_db()
        self.impedimento.refresh_from_db()
        self.assertEqual((self.escala.usuario, self.impedimento.aprovada), (self.user, False))
        self.assertEqual(self.enviadas_para(self.device.expo_token), [])

    def test_escala_confirmada_abre_mas_nao_troca_direto(self):
        self.impedimento.delete()
        self.escala.confirmada = True
        self.escala.save()
        dados = self.como(self.lider).get(f'/api/v1/lider/vagas/{self.escala.pk}/').data
        self.assertTrue(dados['confirmada'])  # o app mostra só tirar da escala ou excluir a função
        resp = self.client.post(
            f'/api/v1/lider/vagas/{self.escala.pk}/escalar/', {'usuario_id': self.disponivel.pk}, format='json')
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'ja_confirmada'))
        self.escala.refresh_from_db()
        self.assertEqual(self.escala.usuario, self.user)

    def test_quem_nao_confirmou_pode_ser_trocado(self):
        self.impedimento.delete()
        Device.objects.create(usuario=self.disponivel, expo_token=OUTRO_TOKEN, plataforma='ios')
        resp = self.como(self.lider).get(f'/api/v1/lider/vagas/{self.escala.pk}/')
        self.assertIsNone(resp.data['pedido'])
        self.assertEqual(resp.data['pessoa'], {'id': self.user.pk, 'nome': 'Maria Silva'})
        self.assertEqual([c['nome'] for c in resp.data['candidatos']], ['João', 'Pedro'])

        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(
                f'/api/v1/lider/vagas/{self.escala.pk}/escalar/', {'usuario_id': self.disponivel.pk}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.escala.refresh_from_db()
        self.assertEqual(self.escala.usuario, self.disponivel)
        self.assertEqual([t for t, _ in self.enviadas_para(self.device.expo_token)], ['Mudança na sua escala'])
        self.assertEqual([t for t, _ in self.enviadas_para(OUTRO_TOKEN)], ['Você foi escalado 🙌'])


class EscolhasDaPessoaTests(VagasTestCase):
    """Dias que a pessoa escolheu (disponibilidade e ofertas) e escalar num deles."""

    def escolhas(self, pessoa, usuario=None):
        return self.como(usuario or self.lider).get(f'/api/v1/lider/pessoas/{pessoa.pk}/escolhas/')

    def resumo(self, pessoa):
        return [(e['evento']['id'], e['disponivel'], e['ja_escalado_em'],
                 [(v['id'], v['se_ofereceu']) for v in e['vagas']])
                for e in self.escolhas(pessoa).data['eventos']]

    def test_disponibilidade_e_oferta_com_as_vagas_de_cada_dia(self):
        Rendimento.objects.create(escala=self.vaga_quarta, candidato=self.disponivel)
        resp = self.escolhas(self.disponivel)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual((resp.data['pessoa']['nome'], resp.data['equipes'], resp.data['servicos_no_mes']),
                         ('João', ['Recepção'], 0))
        self.assertEqual(self.resumo(self.disponivel), [
            (self.evento.pk, True, None, [(self.vaga.pk, False)]),
            (self.outro_evento.pk, False, None, [(self.vaga_quarta.pk, True)]),
        ])

    def test_culto_sem_funcao_das_equipes_do_lider_fica_de_fora(self):
        # Marcou que pode, mas a equipe não serve nesse culto: não há onde escalar.
        sem_funcao = Evento.objects.create(
            nome='Culto sem a Recepção', data_inicio=self.evento.data_inicio + timedelta(days=2),
            data_fim=self.evento.data_fim + timedelta(days=2))
        Disponivel.objects.create(usuario=self.disponivel, evento=sem_funcao,
                                  data_inicio=sem_funcao.data_inicio, data_fim=sem_funcao.data_fim)
        self.assertNotIn(sem_funcao.pk, [e[0] for e in self.resumo(self.disponivel)])

    def test_quantos_mais_podem_ocupar_cada_vaga_e_link_do_culto(self):
        Rendimento.objects.create(escala=self.vaga_quarta, candidato=self.disponivel)
        Rendimento.objects.create(escala=self.vaga_quarta, candidato=self.sem_disp)
        eventos = {e['evento']['id']: e for e in self.escolhas(self.disponivel).data['eventos']}
        (domingo,) = eventos[self.evento.pk]['vagas']
        (quarta,) = eventos[self.outro_evento.pk]['vagas']
        # Domingo: só João está disponível (ele mesmo não conta). Quarta: Pedro também quer.
        self.assertEqual((domingo['outros_querem'], domingo['outros_disponiveis']), (0, 0))
        self.assertEqual((quarta['outros_querem'], quarta['outros_disponiveis']), (1, 0))
        self.assertTrue(all(e['culto_da_equipe'] for e in eventos.values()))

    def test_ocupado_no_horario_nao_conta_como_disponivel(self):
        from ocupado.models import Ocupado
        Ocupado.objects.create(usuario=self.disponivel, data_inicio=self.evento.data_inicio,
                               data_fim=self.evento.data_inicio + timedelta(minutes=30))
        self.assertEqual(self.resumo(self.disponivel), [])

    def test_ja_escalada_aparece_para_contexto(self):
        self.assertEqual(self.resumo(self.user), [(self.evento.pk, False, 'Porta · Recepção', [(self.vaga.pk, False)])])

    def test_so_vagas_das_equipes_do_lider_e_so_os_proximos_60_dias(self):
        louvor = Equipe.objects.create(nome='Louvor')
        MembrosEquipe.objects.create(usuario=self.disponivel, equipe=louvor, aprovado=True)
        Escala.objects.create(funcao=Funcao.objects.create(nome='Vocal', equipe=louvor), evento=self.evento)
        longe = Evento.objects.create(nome='Culto distante', data_inicio=timezone.now() + timedelta(days=70),
                                      data_fim=timezone.now() + timedelta(days=70, hours=2))
        Escala.objects.create(funcao=self.funcao, evento=longe)
        Disponivel.objects.create(usuario=self.disponivel, evento=longe,
                                  data_inicio=longe.data_inicio, data_fim=longe.data_fim)
        self.assertEqual(self.resumo(self.disponivel), [(self.evento.pk, True, None, [(self.vaga.pk, False)])])

    def test_atalho_dias_so_para_quem_tem_dias_para_escolher(self):
        def tem_dias():
            candidatos = self.como(self.lider).get(f'/api/v1/lider/vagas/{self.vaga_quarta.pk}/').data['candidatos']
            return {c['nome']: c['tem_dias'] for c in candidatos}
        # João marcou o domingo (não esta quarta), Pedro não marcou nada.
        self.assertEqual(tem_dias(), {'João': True, 'Pedro': False, 'Maria Silva': False})
        Rendimento.objects.create(escala=self.vaga, candidato=self.sem_disp)  # Pedro se oferece no domingo
        self.assertTrue(tem_dias()['Pedro'])
        # A regra bate com a tela "Dias": quem tem o atalho tem pelo menos um dia lá.
        for pessoa in (self.disponivel, self.sem_disp):
            self.assertTrue(self.escolhas(pessoa).data['eventos'])
        from ocupado.models import Ocupado
        Ocupado.objects.create(usuario=self.disponivel, data_inicio=self.evento.data_inicio,
                               data_fim=self.evento.data_fim)
        self.assertFalse(tem_dias()['João'])

    def test_permissoes(self):
        self.assertEqual(self.escolhas(self.disponivel, usuario=self.user).status_code, 403)
        outro_lider = criar_usuario(username='carlos', cpf='71428793860')
        Lideranca.objects.create(usuario=outro_lider, equipe=Equipe.objects.create(nome='Louvor'))
        self.assertEqual(self.escolhas(self.disponivel, usuario=outro_lider).status_code, 404)
        fora = criar_usuario(username='fora', cpf='86288366757')
        self.assertEqual(self.escolhas(fora).status_code, 404)

    def test_escalar_num_dos_dias_encerra_a_oferta(self):
        Rendimento.objects.create(escala=self.vaga_quarta, candidato=self.disponivel)
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.como(self.lider).post(f'/api/v1/lider/vagas/{self.vaga_quarta.pk}/escalar/',
                                              {'usuario_id': self.disponivel.pk}, format='json')
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(self.client.get('/api/v1/lider/pendencias/').data['ofertas'], [])
        (quarta,) = [e for e in self.escolhas(self.disponivel).data['eventos'] if e['evento']['id'] == self.outro_evento.pk]
        self.assertEqual((quarta['ja_escalado_em'], quarta['vagas']), ('Porta · Recepção', []))


class AgendaTests(PushTestCase):
    def links(self):
        self.autenticar(self.user)
        return self.client.get('/api/v1/me/agenda/').data

    def baixar(self, url, **params):
        self.client.credentials()  # o link funciona sem login
        return self.client.get(url.replace('https://connect.pibvp.org.br', '').replace('http://testserver', ''), params)

    def test_links_e_arquivo(self):
        links = self.links()
        self.assertTrue(links['webcal'].startswith('webcal://'))
        resp = self.baixar(links['https'])
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'text/calendar; charset=utf-8')
        self.assertIn(f'UID:escala-{self.escala.pk}@', resp.content.decode())

    def test_so_uma_escala_e_escala_de_outro(self):
        links = self.links()
        outra = Escala.objects.create(usuario=self.user, funcao=self.funcao, evento=self.evento)
        resp = self.baixar(links['https'], escala=self.escala.pk)
        conteudo = resp.content.decode()
        self.assertIn(f'UID:escala-{self.escala.pk}@', conteudo)
        self.assertNotIn(f'UID:escala-{outra.pk}@', conteudo)

        alheia = Escala.objects.create(
            usuario=criar_usuario(username='joao', cpf='11144477735'), funcao=self.funcao, evento=self.evento)
        self.assertEqual(self.baixar(links['https'], escala=alheia.pk).status_code, 404)

    def test_token_adulterado_ou_senha_trocada(self):
        links = self.links()
        self.assertEqual(self.baixar(links['https'].replace('.ics', 'x.ics')).status_code, 404)
        self.user.set_password('outra-senha-forte-456')
        self.user.save()
        self.assertEqual(self.baixar(links['https']).status_code, 404)


class OfertaParaVagaTests(LiderancaTestCase):
    """Voluntário se oferece para vaga da própria equipe; o líder aprova ou recusa."""

    def setUp(self):
        super().setUp()
        inicio = self.evento.data_inicio + timedelta(days=1)
        self.outro_culto = Evento.objects.create(nome='Culto de Quarta', data_inicio=inicio, data_fim=inicio + timedelta(hours=2))
        self.vaga = Escala.objects.create(funcao=self.funcao, evento=self.outro_culto)
        Escala.objects.create(funcao=self.funcao, evento=self.evento)  # mesmo evento em que Maria já serve: fora
        Escala.objects.create(funcao=Funcao.objects.create(nome='Vocal', equipe=Equipe.objects.create(nome='Louvor')),
                              evento=self.outro_culto)  # equipe da qual Maria não faz parte: fora
        self.post.reset_mock()

    def oferecer(self, metodo='post'):
        self.autenticar(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            return getattr(self.client, metodo)(f'/api/v1/vagas/{self.vaga.pk}/oferta/')

    def test_lista_so_vagas_da_equipe_e_avisa_o_lider(self):
        self.autenticar(self.user)
        self.assertEqual([v['id'] for v in self.client.get('/api/v1/vagas/').data], [self.vaga.pk])
        self.assertEqual(self.client.get('/api/v1/home/').data['vagas_abertas'], 1)

        resp = self.oferecer()
        self.assertTrue(resp.data['me_ofereci'])
        ((titulo, corpo),) = self.enviadas_para(TOKEN_LIDER)
        self.assertEqual(titulo, 'Voluntário para a vaga')
        self.assertTrue(corpo.startswith('Maria Silva · '))
        self.assertEqual(self.client.get('/api/v1/home/').data['vagas_abertas'], 0)
        self.assertEqual(self.como(self.lider).get('/api/v1/home/').data['pendencias_lider'], 0)  # oferta não conta

        self.assertFalse(self.oferecer('delete').data['me_ofereci'])
        self.assertFalse(Rendimento.objects.exists())

    def test_vaga_com_alguem_disponivel_continua_na_lista(self):
        joao = criar_usuario(username='joao', cpf='11144477735')
        MembrosEquipe.objects.create(usuario=joao, equipe=self.equipe, aprovado=True)
        Disponivel.objects.create(usuario=joao, evento=self.outro_culto,
                                  data_inicio=self.outro_culto.data_inicio, data_fim=self.outro_culto.data_fim)
        self.autenticar(self.user)
        self.assertEqual([v['id'] for v in self.client.get('/api/v1/vagas/').data], [self.vaga.pk])
        self.assertEqual(self.client.get('/api/v1/home/').data['vagas_abertas'], 1)

        # Só some quando alguém é escalado.
        self.vaga.usuario = joao
        self.vaga.save()
        self.assertEqual(self.client.get('/api/v1/vagas/').data, [])
        self.assertEqual(self.client.get('/api/v1/home/').data['vagas_abertas'], 0)

    def ofertas_de(self, *nomes, vaga=None):
        """Outras pessoas da equipe se oferecem (direto no banco, como pelo site)."""
        cpfs = {'joao': '11144477735', 'pedro': '12345678909'}
        with self.captureOnCommitCallbacks(execute=True):
            for nome in nomes:
                pessoa = criar_usuario(username=nome, cpf=cpfs[nome])
                MembrosEquipe.objects.create(usuario=pessoa, equipe=self.equipe, aprovado=True)
                Rendimento.objects.create(escala=vaga or self.vaga, candidato=pessoa)

    def aviso_de_ofertas(self):
        from api.models import Aviso
        return Aviso.objects.get(usuario=self.lider, purpose='oferta_lider')

    def test_varias_ofertas_no_mesmo_culto_tocam_o_celular_do_lider_uma_vez(self):
        self.oferecer()
        self.ofertas_de('joao', 'pedro')
        self.assertEqual([t for t, _ in self.enviadas_para(TOKEN_LIDER)], ['Voluntário para a vaga'])
        aviso = self.aviso_de_ofertas()  # um aviso só na caixa, atualizado e de novo não lido
        self.assertEqual((aviso.titulo, aviso.lido_em), ('3 pessoas querem servir', None))
        self.assertTrue(aviso.corpo.startswith('Culto de Quarta · '))

    def oferecer_em_sequencia(self, pessoa, vagas):
        """Ofertas seguidas, como no app: os avisos ao líder ficam agendados e rodam depois de todas.
        Devolve quantos avisos foram agendados."""
        from unittest import mock

        from api.tasks import avisar_ofertas_ao_lider
        agendadas = []
        with mock.patch.object(avisar_ofertas_ao_lider, 'apply_async',
                               side_effect=lambda args, countdown: agendadas.append((args, countdown))), \
                self.captureOnCommitCallbacks(execute=True):
            for vaga in vagas:
                Rendimento.objects.create(escala=vaga, candidato=pessoa)
        self.assertEqual(self.enviadas_para(TOKEN_LIDER), [])  # nada na hora
        self.assertLessEqual({countdown for _, countdown in agendadas}, {180})
        with self.captureOnCommitCallbacks(execute=True):
            for args, _ in agendadas:
                avisar_ofertas_ao_lider(*args)
        return len(agendadas)

    def vaga_em(self, dias, nome=None):
        """Vaga num culto daqui a `dias` dias."""
        inicio = timezone.now() + timedelta(days=dias)
        evento = Evento.objects.create(nome=nome or f'Culto em {dias} dias', data_inicio=inicio,
                                       data_fim=inicio + timedelta(hours=2))
        return Escala.objects.create(funcao=self.funcao, evento=evento)

    def zenas(self):
        pessoa = criar_usuario(username='zenas', cpf='11144477735', first_name='Zenas', last_name='Rita')
        MembrosEquipe.objects.create(usuario=pessoa, equipe=self.equipe, aprovado=True)
        return pessoa

    def avisos_de_oferta(self):
        from api.models import Aviso
        return list(Aviso.objects.filter(usuario=self.lider, purpose='oferta_lider').order_by('escala__evento__data_inicio'))

    def rodar_ofertas_da_semana(self, dias_depois):
        from unittest import mock

        from api.tasks import avisar_ofertas_da_semana
        self.post.reset_mock()
        with mock.patch('django.utils.timezone.now', return_value=timezone.now() + timedelta(days=dias_depois)), \
                self.captureOnCommitCallbacks(execute=True):
            avisar_ofertas_da_semana()
        return self.enviadas_para(TOKEN_LIDER)

    def test_quem_se_oferece_em_varios_cultos_da_semana_gera_um_push_so(self):
        segunda_vaga = Escala.objects.create(funcao=self.funcao, evento=self.outro_culto)
        self.oferecer_em_sequencia(self.zenas(), [self.vaga, segunda_vaga, self.vaga_em(5), self.vaga_em(6)])
        ((titulo, corpo),) = self.enviadas_para(TOKEN_LIDER)
        self.assertEqual(titulo, 'Zenas Rita quer servir')
        self.assertTrue(corpo.startswith('3 cultos · '), corpo)
        (push,) = [m for m in self.mensagens() if m['to'] == TOKEN_LIDER]
        # O toque abre o culto mais próximo (o app atual já sabe abrir a tela do culto).
        self.assertEqual(push['data'], {'tipo': 'oferta_lider', 'escala_id': self.vaga.pk, 'evento_id': self.outro_culto.pk})
        # Na caixa, um aviso por culto.
        self.assertEqual([a.titulo for a in self.avisos_de_oferta()],
                         ['Voluntário para as vagas', 'Voluntário para a vaga', 'Voluntário para a vaga'])
        self.assertTrue(self.avisos_de_oferta()[0].corpo.endswith(' · Porta'))  # duas vagas de Porta: a função uma vez

    def test_varias_pessoas_em_varios_cultos(self):
        self.oferecer()
        joao = criar_usuario(username='joao', cpf='12345678909')
        MembrosEquipe.objects.create(usuario=joao, equipe=self.equipe, aprovado=True)
        self.post.reset_mock()
        self.oferecer_em_sequencia(joao, [self.vaga_em(5), self.vaga_em(6)])
        self.assertEqual([t for t, _ in self.enviadas_para(TOKEN_LIDER)], ['joao quer servir'])

    def test_oferta_em_um_culto_so_continua_abrindo_o_culto(self):
        segunda_vaga = Escala.objects.create(funcao=self.funcao, evento=self.outro_culto)
        self.oferecer_em_sequencia(self.zenas(), [self.vaga, segunda_vaga])
        (push,) = [m for m in self.mensagens() if m['to'] == TOKEN_LIDER]
        self.assertEqual(push['title'], 'Voluntário para as vagas')  # uma pessoa em duas vagas
        self.assertTrue(push['body'].startswith('Zenas Rita · '), push['body'])
        self.assertEqual(push['data']['evento_id'], self.outro_culto.pk)

    def test_culto_depois_da_semana_avisa_quando_entra_na_semana(self):
        zenas = self.zenas()
        vagas = [self.vaga_em(20, 'Culto de Natal'), self.vaga_em(27, 'Culto da Virada')]
        self.assertEqual(self.oferecer_em_sequencia(zenas, vagas), 0)  # nada agendado, nada enviado
        self.assertEqual(self.rodar_ofertas_da_semana(10), [])  # ainda longe
        (aviso,) = self.rodar_ofertas_da_semana(14)  # o Culto de Natal entrou na semana
        self.assertEqual(aviso[0], 'Voluntário para a vaga')
        self.assertIn('Zenas Rita', aviso[1])
        self.assertEqual(self.rodar_ofertas_da_semana(15), [])  # não repete
        self.assertEqual(len(self.rodar_ofertas_da_semana(21)), 1)  # a Virada entrou na semana

    def test_vaga_preenchida_antes_de_entrar_na_semana_nao_avisa(self):
        vaga = self.vaga_em(20)
        self.oferecer_em_sequencia(self.zenas(), [vaga])
        vaga.usuario = self.user
        vaga.save()
        self.assertEqual(self.rodar_ofertas_da_semana(14), [])

    def test_lista_de_vagas_do_lider_conta_quem_se_ofereceu(self):
        def ofertas_na_lista():
            (vaga,) = [v for v in self.como(self.lider).get('/api/v1/lider/vagas/').data if v['id'] == self.vaga.pk]
            return vaga['ofertas'], vaga['disponiveis']
        self.assertEqual(ofertas_na_lista(), (0, 0))
        self.oferecer()
        self.ofertas_de('joao')
        self.assertEqual(ofertas_na_lista(), (2, 0))  # ninguém marcou disponibilidade, mas 2 querem servir
        (vaga,) = [v for v in self.client.get('/api/v1/lider/vagas/').data if v['id'] == self.vaga.pk]
        self.assertEqual(vaga['quem_ofereceu'], ['Maria', 'joao'])  # primeiro nome, por ordem de chegada

    def test_ofertas_nao_contam_no_icone(self):
        self.oferecer()
        self.ofertas_de('joao', 'pedro')
        Desistencia.objects.create(escala=self.escala, usuario=self.user, motivo='Viagem')
        # 3 ofertas + 1 impedimento = 1: quem quer servir aparece na aba Vagas.
        self.assertEqual(self.como(self.lider).get('/api/v1/home/').data['pendencias_lider'], 1)
        # A lista continua trazendo cada oferta (o app 1.0.0 mostra uma a uma).
        self.assertEqual(len(self.client.get('/api/v1/lider/pendencias/').data['ofertas']), 3)

    def test_aviso_de_oferta_abre_o_culto_com_quem_se_ofereceu(self):
        self.oferecer()
        self.ofertas_de('joao')
        # Push e caixa de avisos levam o culto, para o app abrir a tela dele.
        (push,) = [m for m in self.mensagens() if m['to'] == TOKEN_LIDER]
        self.assertEqual(push['data'], {'tipo': 'oferta_lider', 'escala_id': self.vaga.pk, 'evento_id': self.outro_culto.pk})
        (aviso,) = [a for a in self.como(self.lider).get('/api/v1/avisos/').data['avisos'] if a['tipo'] == 'oferta_lider']
        self.assertEqual(aviso['evento_id'], self.outro_culto.pk)

        escalas = self.client.get(f'/api/v1/lider/cultos/{self.outro_culto.pk}/').data['escalas']
        (vaga,) = [e for e in escalas if e['id'] == self.vaga.pk]
        self.assertEqual([p['nome'] for p in vaga['ofertas']], ['Maria Silva', 'joao'])
        self.assertEqual(vaga['disponiveis'], 0)

    def test_outro_culto_ou_depois_de_12h_avisa_de_novo(self):
        from api.models import Aviso
        self.oferecer()
        outro = Escala.objects.create(funcao=self.funcao, evento=Evento.objects.create(
            nome='Culto de Sexta', data_inicio=self.outro_culto.data_inicio + timedelta(days=2),
            data_fim=self.outro_culto.data_fim + timedelta(days=2)))
        self.ofertas_de('joao', vaga=outro)
        self.assertEqual(len(self.enviadas_para(TOKEN_LIDER)), 2)

        Aviso.objects.filter(usuario=self.lider).update(criado_em=timezone.now() - timedelta(hours=13))
        self.ofertas_de('pedro')
        self.assertEqual(len(self.enviadas_para(TOKEN_LIDER)), 3)

    def test_lider_aprova_e_os_outros_sao_avisados(self):
        self.oferecer()
        joao = criar_usuario(username='joao', cpf='11144477735')
        MembrosEquipe.objects.create(usuario=joao, equipe=self.equipe, aprovado=True)
        Device.objects.create(usuario=joao, expo_token=OUTRO_TOKEN, plataforma='ios')
        Rendimento.objects.create(escala=self.vaga, candidato=joao)

        resp = self.como(self.lider).get('/api/v1/lider/pendencias/')
        self.assertEqual([o['pessoa']['nome'] for o in resp.data['ofertas']], ['Maria Silva', 'joao'])
        candidatos = self.client.get(f'/api/v1/lider/vagas/{self.vaga.pk}/').data['candidatos']
        self.assertEqual([c['se_ofereceu'] for c in candidatos], [True, True])

        oferta = Rendimento.objects.get(candidato=self.user)
        self.post.reset_mock()
        self.assertEqual(self.acao('ofertas', oferta.pk, 'aprovar').status_code, 204)
        self.vaga.refresh_from_db()
        self.assertEqual(self.vaga.usuario, self.user)
        self.assertEqual([t for t, _ in self.enviadas_para(self.device.expo_token)], ['Você foi escalado 🙌'])
        self.assertEqual(self.enviadas_para(OUTRO_TOKEN), [])  # quem não ficou com a vaga não recebe push
        self.assertEqual(list(Rendimento.objects.values_list('candidato', 'aprovada')), [(self.user.pk, True)])
        self.assertEqual(self.client.get('/api/v1/lider/pendencias/').data['ofertas'], [])

    def test_lider_recusa(self):
        self.oferecer()
        oferta = Rendimento.objects.get()
        self.post.reset_mock()
        self.assertEqual(self.acao('ofertas', oferta.pk, 'recusar').status_code, 204)
        self.assertFalse(Rendimento.objects.exists())
        self.vaga.refresh_from_db()
        self.assertIsNone(self.vaga.usuario)
        self.assertEqual(self.enviadas_para(self.device.expo_token), [])  # recusa sem push

    def test_nao_se_oferece_para_vaga_de_outra_equipe_nem_ocupada(self):
        self.autenticar(self.user)
        alheia = Escala.objects.exclude(funcao=self.funcao).get()
        resp = self.client.post(f'/api/v1/vagas/{alheia.pk}/oferta/')
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'vaga_indisponivel'))
        self.vaga.usuario = criar_usuario(username='joao', cpf='11144477735')
        self.vaga.save()
        resp = self.client.post(f'/api/v1/vagas/{self.vaga.pk}/oferta/')
        self.assertEqual(resp.data['code'], 'vaga_indisponivel')


class CultosDoLiderTests(LiderancaTestCase):
    def setUp(self):
        super().setUp()
        self.joao = criar_usuario(username='joao', cpf='11144477735', first_name='João')
        Device.objects.create(usuario=self.joao, expo_token=OUTRO_TOKEN, plataforma='ios')
        Escala.objects.create(usuario=self.joao, funcao=self.funcao, evento=self.evento, confirmada=True)
        Escala.objects.create(funcao=self.funcao, evento=self.evento)  # vaga
        # Outra equipe no mesmo culto: não aparece nem recebe pedido.
        louvor = Funcao.objects.create(nome='Vocal', equipe=Equipe.objects.create(nome='Louvor'))
        self.pedro = criar_usuario(username='pedro', cpf='12345678909')
        Device.objects.create(usuario=self.pedro, expo_token=TOKEN_LIDER.replace('c', 'd'), plataforma='ios')
        Escala.objects.create(usuario=self.pedro, funcao=louvor, evento=self.evento)
        self.post.reset_mock()

    def test_lista_detalhe_e_pedido_de_confirmacao(self):
        (culto,) = self.como(self.lider).get('/api/v1/lider/cultos/').data
        self.assertEqual((culto['id'], culto['total'], culto['confirmadas'], culto['pendentes'], culto['vagas']),
                         (self.evento.pk, 3, 1, 1, 1))
        self.assertEqual(culto['por_equipe'], [{'equipe_id': self.equipe.pk, 'equipe': self.equipe.nome,
                                                'total': 3, 'vagas': 1, 'confirmadas': 1, 'pendentes': 1}])

        resp = self.client.get(f'/api/v1/lider/cultos/{self.evento.pk}/')
        self.assertEqual(
            [(e['pessoa'] and e['pessoa']['nome'], e['confirmada']) for e in resp.data['escalas']],
            [('Maria Silva', False), ('João', True), (None, False)])

        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(f'/api/v1/lider/cultos/{self.evento.pk}/pedir-confirmacao/')
        self.assertEqual(resp.data, {'pendentes': 1})
        # Só Maria (não confirmou, equipe do líder): nem João (confirmado) nem Pedro (outra equipe).
        self.assertEqual([m['to'] for m in self.mensagens()], [self.device.expo_token])
        self.assertEqual(self.mensagens()[0]['title'], 'Confirma sua escala?')
        self.assertEqual([m.to for m in mail.outbox], [[self.user.email]])  # sem canal = e-mail e app

    def test_pedir_confirmacao_so_pelo_app_nao_manda_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.como(self.lider).post(f'/api/v1/lider/cultos/{self.evento.pk}/pedir-confirmacao/',
                                              {'canal': 'app'}, format='json')
        self.assertEqual(resp.data, {'pendentes': 1})
        self.assertEqual([m['to'] for m in self.mensagens()], [self.device.expo_token])
        self.assertEqual(mail.outbox, [])

    def test_lider_de_duas_equipes_ve_contagem_por_equipe(self):
        Lideranca.objects.create(usuario=self.lider, equipe=Equipe.objects.get(nome='Louvor'))
        (culto,) = self.como(self.lider).get('/api/v1/lider/cultos/').data
        self.assertEqual((culto['total'], culto['pendentes']), (4, 2))
        self.assertEqual([(e['equipe'], e['total'], e['pendentes']) for e in culto['por_equipe']],
                         [('Louvor', 1, 1), (self.equipe.nome, 3, 1)])

    def test_lider_de_outra_equipe_nao_ve(self):
        lider_de_fora = criar_usuario(username='ze', cpf='98765432100')
        Lideranca.objects.create(usuario=lider_de_fora, equipe=Equipe.objects.create(nome='Mídia'))
        self.assertEqual(self.como(lider_de_fora).get('/api/v1/lider/cultos/').data, [])
        self.assertEqual(self.client.get(f'/api/v1/lider/cultos/{self.evento.pk}/').status_code, 404)
        self.assertEqual(self.client.post(f'/api/v1/lider/cultos/{self.evento.pk}/pedir-confirmacao/').status_code, 404)
        self.post.assert_not_called()


class PedirDisponibilidadePeloAppTests(LiderancaTestCase):
    def setUp(self):
        super().setUp()
        self.escala.delete()  # a da base é "agora + 3 dias": no fim do mês cairia no mês do pedido
        self.joao = criar_usuario(username='joao', cpf='11144477735', first_name='João')
        MembrosEquipe.objects.create(usuario=self.joao, equipe=self.equipe, aprovado=True)
        hoje = timezone.localdate()
        self.ano, self.mes = (hoje.year + 1, 1) if hoje.month == 12 else (hoje.year, hoje.month + 1)
        inicio = timezone.make_aware(datetime(self.ano, self.mes, 15, 19, 0))
        culto = Evento.objects.create(nome='Culto do mês', data_inicio=inicio, data_fim=inicio + timedelta(hours=2))
        Disponivel.objects.create(usuario=self.joao, evento=culto, data_inicio=culto.data_inicio, data_fim=culto.data_fim)
        self.post.reset_mock()

    def test_mostra_quem_falta_e_pede_so_pelo_app(self):
        resp = self.como(self.lider).get('/api/v1/lider/disponibilidade/')
        self.assertEqual((resp.data['equipe_id'], resp.data['ano'], resp.data['mes']), (self.equipe.pk, self.ano, self.mes))
        self.assertEqual([p['nome'] for p in resp.data['faltantes']], ['Maria Silva'])
        self.assertEqual(resp.data['membros'], 2)
        self.assertEqual(resp.data['marcaram'], [{'id': self.joao.pk, 'nome': 'João', 'marcados': 1, 'ofertas': 0, 'escalas': 0}])

        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post('/api/v1/lider/disponibilidade/pedir/', {
                'equipe_id': self.equipe.pk, 'ano': self.ano, 'mes': self.mes, 'canal': 'app'}, format='json')
        self.assertEqual(resp.data, {'faltantes': 1})
        self.assertEqual([(m['to'], m['title']) for m in self.mensagens()],
                         [(self.device.expo_token, 'Quando você pode servir?')])
        self.assertEqual(mail.outbox, [])

    def vaga_no_mes(self, usuario=None, equipe=None):
        funcao = Funcao.objects.create(nome='Outra', equipe=equipe or self.equipe)
        return Escala.objects.create(funcao=funcao, evento=Evento.objects.get(nome='Culto do mês'), usuario=usuario)

    def situacao(self):
        dados = self.como(self.lider).get(f'/api/v1/lider/disponibilidade/?ano={self.ano}&mes={self.mes}').data
        listas = {k: [p['nome'] for p in dados[k]]
                  for k in ('marcaram', 'querem_servir', 'escalados', 'so_outras_equipes', 'faltantes')}
        self.assertEqual(sum(map(len, listas.values())), dados['membros'])  # cada pessoa numa lista só
        return listas, dados

    def pedir(self):
        self.post.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.como(self.lider).post('/api/v1/lider/disponibilidade/pedir/', {
                'equipe_id': self.equipe.pk, 'ano': self.ano, 'mes': self.mes, 'canal': 'todos'}, format='json')
        return resp.data['faltantes'], len(mail.outbox), len(self.mensagens())

    def test_quem_quer_servir_aparece_e_nao_recebe_o_pedido(self):
        Rendimento.objects.create(escala=self.vaga_no_mes(), candidato=self.user)
        listas, dados = self.situacao()
        self.assertEqual((listas['querem_servir'], listas['faltantes']), (['Maria Silva'], []))
        self.assertEqual(dados['querem_servir'][0]['ofertas'], 1)
        self.assertEqual(self.pedir(), (0, 0, 0))

    def test_quem_marcou_e_se_ofereceu_fica_em_marcaram_com_as_duas_contagens(self):
        Rendimento.objects.create(escala=self.vaga_no_mes(), candidato=self.joao)
        listas, dados = self.situacao()
        self.assertEqual((listas['marcaram'], listas['querem_servir']), (['João'], []))
        self.assertEqual((dados['marcaram'][0]['marcados'], dados['marcaram'][0]['ofertas']), (1, 1))

    def test_escalado_na_equipe_no_mes_nao_recebe_o_pedido(self):
        self.vaga_no_mes(usuario=self.user)
        listas, dados = self.situacao()
        self.assertEqual((listas['escalados'], listas['faltantes']), (['Maria Silva'], []))
        self.assertEqual(dados['escalados'][0]['escalas'], 1)
        self.assertEqual(self.pedir(), (0, 0, 0))

    def test_pedido_do_site_tambem_pula_quem_esta_escalado(self):
        from escalaconnect.tasks_availability import disparar_pedido_disponibilidades
        self.vaga_no_mes(usuario=self.user)
        self.vaga_no_mes()  # vaga aberta (sem pessoa) não atrapalha a conta
        resultado = disparar_pedido_disponibilidades(ano=self.ano, mes=self.mes, equipe_id=self.equipe.pk)
        self.assertEqual((resultado['usuarios_faltantes'], mail.outbox), (0, []))

    def test_escala_ou_oferta_em_outra_equipe_nao_conta(self):
        outra = Equipe.objects.create(nome='Louvor')
        self.vaga_no_mes(usuario=self.user, equipe=outra)
        Rendimento.objects.create(escala=self.vaga_no_mes(equipe=outra), candidato=self.user)
        self.assertEqual(self.situacao()[0]['faltantes'], ['Maria Silva'])
        self.assertEqual(self.pedir(), (1, 1, 1))

    def test_equipe_de_outro_lider_e_voluntario(self):
        outra = Equipe.objects.create(nome='Louvor')
        resp = self.como(self.lider).post('/api/v1/lider/disponibilidade/pedir/', {
            'equipe_id': outra.pk, 'ano': self.ano, 'mes': self.mes, 'canal': 'todos'}, format='json')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(self.client.get(f'/api/v1/lider/disponibilidade/?equipe={outra.pk}').status_code, 404)
        self.assertEqual(self.como(self.user).get('/api/v1/lider/disponibilidade/').status_code, 403)
        self.post.assert_not_called()


class VagasPertoDoCultoTests(LiderancaTestCase):
    """O líder é lembrado das vagas ainda abertas 5 dias, 3 dias e 1 dia (véspera) antes do culto."""

    def setUp(self):
        super().setUp()
        self.domingo = self.culto('Culto de Domingo', 15, 9, 45)  # dom 15/12/2030
        self.vaga = Escala.objects.create(funcao=self.funcao, evento=self.domingo)

    def culto(self, nome, dia, hora, minuto=0):
        inicio = timezone.make_aware(datetime(2030, 12, dia, hora, minuto))
        return Evento.objects.create(nome=nome, data_inicio=inicio, data_fim=inicio + timedelta(hours=2))

    def rodar(self, dia, hora=10):
        """Roda a tarefa diária como se fosse `dia`/12/2030 às `hora`; devolve os pushes do líder."""
        from unittest import mock

        from api.tasks import avisar_vagas_aos_lideres
        self.post.reset_mock()
        agora = timezone.make_aware(datetime(2030, 12, dia, hora, 0))
        with mock.patch('django.utils.timezone.now', return_value=agora), \
                self.captureOnCommitCallbacks(execute=True):
            avisar_vagas_aos_lideres()
        return self.enviadas_para(TOKEN_LIDER)

    def avisos(self):
        from api.models import Aviso
        return list(Aviso.objects.filter(usuario=self.lider, purpose='vaga_lider').order_by('escala__evento__data_inicio'))

    def test_lembra_5_dias_3_dias_e_vespera(self):
        self.assertEqual(self.rodar(10), [('1 vaga aberta no dom 15/12', 'Culto de Domingo · 09:45 · Porta')])
        self.assertEqual(self.rodar(11), [])  # 4 dias antes: nada
        self.assertEqual(len(self.rodar(12)), 1)  # 3 dias antes
        self.assertEqual(self.rodar(13), [])
        self.assertEqual(self.rodar(14), [('1 vaga aberta amanhã', 'Culto de Domingo · 09:45 · Porta')])
        self.assertEqual(self.rodar(15, hora=8), [])  # no dia, não
        self.assertEqual(len(self.avisos()), 3)
        # Tocar abre a tela do culto (o app das lojas já sabe abrir).
        self.rodar(14)
        self.assertEqual(self.avisos()[-1].tipo, 'oferta_lider')

    def test_nao_repete_no_mesmo_dia(self):
        self.assertEqual(len(self.rodar(10)), 1)
        self.assertEqual(self.rodar(10, hora=15), [])

    def test_vaga_preenchida_nao_lembra(self):
        self.vaga.usuario = self.user
        self.vaga.save()
        self.post.reset_mock()
        self.assertEqual(self.rodar(10), [])

    def test_so_o_lider_a_equipe_nao_e_chamada(self):
        self.rodar(10)
        self.assertEqual(self.enviadas_para(self.device.expo_token), [])  # Maria é da equipe, tem o app e não recebe nada

    def test_varios_cultos_num_push_so_e_cita_quem_quer_servir(self):
        quarta = self.culto('Culto de Quarta', 11, 19, 30)  # véspera no dia 10, junto com os 5 dias do domingo
        Escala.objects.create(funcao=self.funcao, evento=quarta)
        Escala.objects.create(funcao=Funcao.objects.create(nome='Som', equipe=self.equipe), evento=quarta)
        Escala.objects.create(funcao=Funcao.objects.create(nome='Vocal', equipe=Equipe.objects.create(nome='Louvor')),
                              evento=quarta)  # equipe que ela não lidera: fora
        Rendimento.objects.create(escala=self.vaga, candidato=self.user, aprovada=False)

        self.assertEqual(self.rodar(10), [('Vagas abertas em 2 cultos', '3 vagas · amanhã e dom 15/12 · 1 quer servir')])
        (push,) = [m for m in self.mensagens() if m['to'] == TOKEN_LIDER]
        self.assertEqual(push['data']['tipo'], 'oferta_lider')
        self.assertEqual(push['data']['evento_id'], quarta.pk)  # abre o culto mais próximo
        # Na caixa, um aviso por culto.
        self.assertEqual([(a.titulo, a.corpo) for a in self.avisos()], [
            ('2 vagas abertas amanhã', 'Culto de Quarta · 19:30 · Porta e Som'),
            ('1 vaga aberta no dom 15/12', 'Culto de Domingo · 09:45 · Porta · 1 quer servir'),
        ])

    def test_desligado_nas_configuracoes(self):
        from django.test import override_settings
        with override_settings(VAGAS_LIDER_ATIVO=False):
            self.assertEqual(self.rodar(10), [])
