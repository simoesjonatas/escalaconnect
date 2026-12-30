"""Líder tira alguém da escala (vaga fica aberta) ou exclui a função do culto, no app e no site."""
from datetime import timedelta

from django.test import Client
from django.utils import timezone

from equipe.models import Equipe, Lideranca
from escala.models import Desistencia, Escala, Funcao, Rendimento
from evento.models import Evento, Notification

from .test_conta import criar_usuario
from .test_lideranca import LiderancaTestCase
from .test_push import TOKEN


class TirarEExcluirTestCase(LiderancaTestCase):
    def tirar(self, usuario=None, escala=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.como(usuario or self.lider).post(f'/api/v1/lider/vagas/{(escala or self.escala).pk}/tirar/')

    def excluir(self, usuario=None, escala=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.como(usuario or self.lider).delete(f'/api/v1/lider/escalas/{(escala or self.escala).pk}/')


class TirarDaEscalaTests(TirarEExcluirTestCase):
    def test_tira_quem_confirmou_e_a_vaga_abre_para_a_equipe(self):
        self.escala.confirmada = True
        self.escala.save()
        self.assertEqual(self.tirar().status_code, 204)
        self.escala.refresh_from_db()
        self.assertEqual((self.escala.usuario, self.escala.confirmada, self.escala.data_confirmacao), (None, False, None))
        ((titulo, corpo),) = self.enviadas_para(TOKEN)
        self.assertEqual(titulo, 'Mudança na sua escala')
        self.assertIn('A liderança tirou você de Porta', corpo)
        self.assertTrue(Notification.objects.filter(usuario=self.user, purpose=Notification.PURPOSE_REMOVED).exists())
        # Vaga aberta: a própria equipe pode se oferecer.
        outra = criar_usuario(username='rui', cpf='11144477735')
        from equipe.models import MembrosEquipe
        MembrosEquipe.objects.create(usuario=outra, equipe=self.equipe, aprovado=True)
        self.assertEqual(self.como(outra).post(f'/api/v1/vagas/{self.escala.pk}/oferta/').status_code, 200)
        self.assertTrue(Rendimento.objects.filter(escala=self.escala, candidato=outra).exists())

    def test_com_pedido_a_espera_pede_para_decidir_o_pedido(self):
        Desistencia.objects.create(escala=self.escala, usuario=self.user, motivo='Viagem')
        resp = self.tirar()
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'pedido_pendente'))
        self.escala.refresh_from_db()
        self.assertEqual(self.escala.usuario, self.user)

    def test_vaga_ja_aberta_e_equipe_de_outro_lider(self):
        self.escala.clear_escala()
        self.assertEqual(self.tirar().data['code'], 'vaga_aberta')
        som = Equipe.objects.create(nome='Som')
        outro_lider = criar_usuario(username='beto', cpf='98765432100')
        Lideranca.objects.create(usuario=outro_lider, equipe=som)
        self.assertEqual(self.tirar(usuario=outro_lider).status_code, 404)
        self.assertEqual(self.tirar(usuario=self.user).status_code, 403)  # voluntário

    def test_evento_que_ja_terminou_nao_muda(self):
        Evento.objects.filter(pk=self.evento.pk).update(
            data_inicio=timezone.now() - timedelta(hours=3), data_fim=timezone.now() - timedelta(hours=1))
        self.assertEqual(self.tirar().status_code, 404)
        self.assertEqual(self.excluir().status_code, 404)


class ExcluirEscalaTests(TirarEExcluirTestCase):
    def test_exclui_a_funcao_e_avisa_quem_estava(self):
        self.assertEqual(self.excluir().status_code, 204)
        self.assertFalse(Escala.objects.filter(pk=self.escala.pk).exists())
        ((titulo, corpo),) = self.enviadas_para(TOKEN)
        self.assertEqual(titulo, 'Mudança na sua escala')
        self.assertIn('Porta saiu de Culto', corpo)
        (msg,) = [m for m in self.mensagens() if m['to'] == TOKEN]
        self.assertEqual(msg['data']['tipo'], 'saiu_da_escala')
        self.assertIsNone(msg['data'].get('escala_id'))

    def test_vaga_aberta_exclui_com_as_ofertas_sem_aviso(self):
        vaga = Escala.objects.create(funcao=Funcao.objects.create(nome='Café', equipe=self.equipe), evento=self.evento)
        Rendimento.objects.create(escala=vaga, candidato=self.user)
        self.post.reset_mock()
        self.assertEqual(self.excluir(escala=vaga).status_code, 204)
        self.assertFalse(Rendimento.objects.filter(escala_id=vaga.pk).exists())
        self.assertEqual(self.enviadas_para(TOKEN), [])


class NoSiteTests(TirarEExcluirTestCase):
    def navegador(self, usuario):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente

    def test_tirar_pelo_site_avisa_e_so_por_post(self):
        cliente = self.navegador(self.lider)
        cliente.get(f'/api/escala/escala/{self.escala.pk}/cancelar/')  # link antigo por GET não muda nada
        self.escala.refresh_from_db()
        self.assertEqual(self.escala.usuario, self.user)
        with self.captureOnCommitCallbacks(execute=True):
            cliente.post(f'/api/escala/escala/{self.escala.pk}/cancelar/')
        self.escala.refresh_from_db()
        self.assertIsNone(self.escala.usuario)
        self.assertEqual(len(self.enviadas_para(TOKEN)), 1)

    def test_lider_da_equipe_exclui_pelo_site_e_outro_nao(self):
        som = Equipe.objects.create(nome='Som')
        outro_lider = criar_usuario(username='beto', cpf='98765432100')
        Lideranca.objects.create(usuario=outro_lider, equipe=som)
        url = f'/api/escala/{self.escala.pk}/excluir/'
        self.assertEqual(self.navegador(outro_lider).post(url).status_code, 403)
        self.assertTrue(Escala.objects.filter(pk=self.escala.pk).exists())
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.navegador(self.lider).post(url)
        self.assertRedirects(resp, f'/api/events/{self.evento.pk}/escalas/', fetch_redirect_response=False)
        self.assertFalse(Escala.objects.filter(pk=self.escala.pk).exists())
        self.assertEqual(len(self.enviadas_para(TOKEN)), 1)
