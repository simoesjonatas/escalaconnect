"""Comunicados: líder → equipe, admin → todos ou só líderes; push para quem tem o app, e-mail para os outros."""
from django.core import mail

from api.models import Aviso, Comunicado, Device
from equipe.models import Equipe, Lideranca, MembrosEquipe

from .test_conta import criar_usuario
from .test_lideranca import TOKEN_LIDER, LiderancaTestCase
from .test_push import OUTRO_TOKEN, TOKEN

URL = '/api/v1/comunicados/'


class ComunicadoTestCase(LiderancaTestCase):
    """Recepção: Maria (com app) e Pedro (sem app, com e-mail), líder Ana. Som: João (com app), fora da Recepção."""

    def setUp(self):
        super().setUp()
        self.pedro = criar_usuario(username='pedro', cpf='12345678909', first_name='Pedro', email='pedro@exemplo.com')
        MembrosEquipe.objects.create(usuario=self.pedro, equipe=self.equipe, aprovado=True)
        self.som = Equipe.objects.create(nome='Som')
        self.joao = criar_usuario(username='joao', cpf='11144477735', first_name='João')
        MembrosEquipe.objects.create(usuario=self.joao, equipe=self.som, aprovado=True)
        Device.objects.create(usuario=self.joao, expo_token=OUTRO_TOKEN, plataforma='ios')
        self.admin = criar_usuario(username='admin', cpf='98765432100', first_name='Rui', is_staff=True)

    def enviar(self, usuario, **corpo):
        corpo = {'titulo': 'Ensaio', 'texto': 'Ensaio sábado às 16h.', 'para': 'equipe',
                 'equipe_id': self.equipe.pk, **corpo}
        with self.captureOnCommitCallbacks(execute=True):
            return self.como(usuario).post(URL, corpo, format='json')


class EnviarTests(ComunicadoTestCase):
    def test_lider_manda_para_a_equipe_push_e_email(self):
        resp = self.enviar(self.lider)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['pessoas'], 2)  # Maria e Pedro; a líder não recebe o próprio
        ((titulo, corpo),) = self.enviadas_para(TOKEN)
        self.assertEqual(titulo, 'Ensaio')
        self.assertEqual(corpo, 'Ana Líder · líder da equipe Recepção: Ensaio sábado às 16h.')
        (msg,) = [m for m in self.mensagens() if m['to'] == TOKEN]
        self.assertEqual(msg['data']['tipo'], 'comunicado')
        self.assertEqual(msg['data']['comunicado_id'], resp.data['id'])
        self.assertEqual(self.enviadas_para(OUTRO_TOKEN), [])  # João é do Som
        self.assertEqual(self.enviadas_para(TOKEN_LIDER), [])
        # Pedro não tem o app: vai por e-mail, e o comunicado também fica no sino dele.
        (email,) = mail.outbox
        self.assertEqual(email.to, ['pedro@exemplo.com'])
        self.assertEqual(email.subject, 'Comunicado: Ensaio')
        self.assertIn('Ensaio sábado às 16h.', email.alternatives[0][0])
        self.assertEqual(Aviso.objects.filter(comunicado_id=resp.data['id']).count(), 2)
        comunicado = Comunicado.objects.get()
        self.assertEqual(list(comunicado.destinatarios.filter(por_email=True).values_list('usuario__username', flat=True)),
                         ['pedro'])

    def test_rodar_de_novo_nao_repete_aviso_nem_email(self):
        from api.comunicados import entregar
        resp = self.enviar(self.lider)
        with self.captureOnCommitCallbacks(execute=True):
            entregar(resp.data['id'])
        self.assertEqual(Aviso.objects.filter(comunicado_id=resp.data['id']).count(), 2)
        self.assertEqual(len(mail.outbox), 1)

    def test_lider_so_manda_para_a_propria_equipe(self):
        self.assertEqual(self.enviar(self.lider, equipe_id=self.som.pk).status_code, 400)
        self.assertEqual(self.enviar(self.lider, para='todos').data['code'], 'sem_permissao')
        self.assertEqual(self.enviar(self.user).status_code, 403)  # quem não lidera nem entra
        self.assertFalse(Comunicado.objects.exists())

    def test_admin_manda_para_todos_e_so_para_lideres(self):
        self.assertEqual(self.enviar(self.admin, para='todos', equipe_id=None).data['pessoas'], 4)
        Lideranca.objects.create(usuario=self.joao, equipe=self.som)
        self.post.reset_mock()
        self.assertEqual(self.enviar(self.admin, para='lideres', equipe_id=None).data['pessoas'], 2)
        self.assertEqual({m['to'] for m in self.mensagens()}, {TOKEN_LIDER, OUTRO_TOKEN})
        self.assertEqual(self.enviar(self.admin, equipe_id=self.som.pk).status_code, 201)  # admin: qualquer equipe

    def test_sem_login_401(self):
        self.client.credentials()
        for rota in (URL, f'{URL}destinos/', f'{URL}1/'):
            self.assertEqual(self.client.get(rota).status_code, 401)

    def test_titulo_e_texto_obrigatorios_e_limite(self):
        self.assertEqual(self.enviar(self.lider, texto='   ').status_code, 400)
        self.assertEqual(self.enviar(self.lider, texto='x' * 1001).status_code, 400)
        self.assertEqual(self.enviar(self.lider, texto='x' * 1000).status_code, 201)


class DestinosELeituraTests(ComunicadoTestCase):
    def test_destinos_com_contagem(self):
        destinos = self.como(self.lider).get(f'{URL}destinos/').data['destinos']
        self.assertEqual(destinos, [{'para': 'equipe', 'equipe_id': self.equipe.pk, 'rotulo': 'Equipe Recepção',
                                     'pessoas': 2, 'no_app': 1, 'por_email': 1}])
        rotulos = [d['rotulo'] for d in self.como(self.admin).get(f'{URL}destinos/').data['destinos']]
        self.assertEqual(rotulos, ['Todos do app', 'Só os líderes', 'Equipe Recepção', 'Equipe Som'])

    def test_abrir_marca_lido_e_quem_mandou_ve_os_numeros(self):
        pk = self.enviar(self.lider).data['id']
        self.assertEqual(self.como(self.joao).get(f'{URL}{pk}/').status_code, 404)  # não recebeu
        lido = self.como(self.user).get(f'{URL}{pk}/').data
        self.assertEqual((lido['titulo'], lido['meu']), ('Ensaio', False))
        self.assertNotIn('lidos', lido)
        self.assertIsNotNone(Aviso.objects.get(usuario=self.user, comunicado_id=pk).lido_em)
        (enviado,) = self.como(self.lider).get(URL).data['comunicados']
        self.assertEqual((enviado['pessoas'], enviado['lidos'], enviado['por_email']), (2, 1, 1))
        self.assertEqual(enviado['para'], 'Equipe Recepção')
        self.assertTrue(self.como(self.lider).get(f'{URL}{pk}/').data['meu'])
