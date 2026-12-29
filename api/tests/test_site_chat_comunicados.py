"""Chat do culto e comunicados no site (login por sessão), com as mesmas regras do app."""
from django.core import mail
from django.test import Client

from api.models import Comunicado, DestinatarioDoComunicado
from escala.models import LeituraDoChat, MensagemDoCulto
from evento.models import Evento

from .test_chat import ChatTestCase
from .test_comunicados import ComunicadoTestCase
from .test_conta import criar_usuario

FETCH = {'HTTP_X_REQUESTED_WITH': 'fetch'}


def navegador(usuario):
    cliente = Client()
    cliente.force_login(usuario)
    return cliente


class ChatNoSiteTests(ChatTestCase):
    def setUp(self):
        super().setUp()
        self.pagina = f'/api/escala/chat/{self.evento.pk}/'

    def test_pagina_mostra_as_conversas_e_marca_como_lida(self):
        MensagemDoCulto.objects.create(evento=self.evento, equipe=None, autor=self.joao, texto='Chego às 18h')
        resp = navegador(self.user).get(self.pagina)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Chego às 18h')
        self.assertEqual([a['titulo'] for a in resp.context['abas']], ['Culto', 'Recepção'])
        self.assertTrue(resp.context['pode_escrever'])
        self.assertEqual(LeituraDoChat.objects.get(usuario=self.user, equipe=None).ultima_lida,
                         MensagemDoCulto.objects.get().pk)

    def test_quem_nao_serve_no_culto_volta_para_minhas_escalas(self):
        de_fora = criar_usuario(username='pedro', cpf='12345678909')
        resp = navegador(de_fora).get(self.pagina)
        self.assertRedirects(resp, '/api/escala/minhas-escalas/', fetch_redirect_response=False)
        # Conversa de equipe que não é dela: não abre.
        resp = navegador(self.joao).get(f'{self.pagina}?equipe={self.equipe.pk}')
        self.assertNotEqual(resp.status_code, 200)

    def test_envia_com_mencao_e_resposta_e_devolve_a_lista(self):
        original = MensagemDoCulto.objects.create(evento=self.evento, equipe=None, autor=self.joao, texto='Quem leva?')
        with self.captureOnCommitCallbacks(execute=True):
            resp = navegador(self.user).post(f'{self.pagina}enviar/', {
                'texto': 'Eu levo, @João', 'mencoes': [str(self.joao.pk)], 'resposta_a': str(original.pk)}, **FETCH)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '<strong class="chat-mencao">@João</strong>', html=False)
        mensagem = MensagemDoCulto.objects.latest('pk')
        self.assertEqual(mensagem.resposta_a, original)
        self.assertEqual(list(mensagem.mencionados.all()), [self.joao])
        self.assertEqual(len(self.enviadas_para(self.mensagens()[0]['to'])), 1)  # João avisado na hora

    def test_texto_e_escapado(self):
        MensagemDoCulto.objects.create(evento=self.evento, equipe=None, autor=self.joao, texto='<b>oi</b>')
        resp = navegador(self.user).get(f'{self.pagina}mensagens/', **FETCH)
        self.assertContains(resp, '&lt;b&gt;oi&lt;/b&gt;')
        self.assertNotContains(resp, '<b>oi</b>')

    def test_recusa_mostra_o_motivo(self):
        Evento.objects.filter(pk=self.evento.pk).update(chat_bloqueado=True)
        resp = navegador(self.user).post(f'{self.pagina}enviar/', {'texto': 'oi'}, **FETCH)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.content.decode(), 'O chat deste culto foi bloqueado pela administração.')
        # Sem script: volta para a página com a mensagem.
        resp = navegador(self.user).post(f'{self.pagina}enviar/', {'texto': 'oi'})
        self.assertRedirects(resp, self.pagina, fetch_redirect_response=False)
        self.assertFalse(MensagemDoCulto.objects.exists())

    def test_apagar_so_a_propria_ou_lider(self):
        mensagem = MensagemDoCulto.objects.create(evento=self.evento, equipe=None, autor=self.joao, texto='oi')
        resp = navegador(self.user).post(f'/api/escala/chat/mensagem/{mensagem.pk}/apagar/', **FETCH)
        self.assertEqual(resp.status_code, 403)
        resp = navegador(self.lider).post(f'/api/escala/chat/mensagem/{mensagem.pk}/apagar/', **FETCH)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(MensagemDoCulto.objects.exists())

    def test_silenciar_e_bloquear(self):
        navegador(self.user).post(f'{self.pagina}silenciar/', {'equipe': self.equipe.pk, 'silenciada': '1'})
        self.assertTrue(LeituraDoChat.objects.get(usuario=self.user, equipe=self.equipe).silenciada)
        navegador(self.user).post(f'{self.pagina}bloquear/', {'bloqueado': '1'})
        self.evento.refresh_from_db()
        self.assertFalse(self.evento.chat_bloqueado)  # só o admin bloqueia
        admin = criar_usuario(username='admin', cpf='98765432100', is_staff=True)
        navegador(admin).post(f'{self.pagina}bloquear/', {'bloqueado': '1'})
        self.evento.refresh_from_db()
        self.assertTrue(self.evento.chat_bloqueado)
        resp = navegador(self.user).get(self.pagina)
        self.assertContains(resp, 'bloqueado pela administração')
        self.assertNotContains(resp, 'id="chat-form"')

    def test_botao_na_escala_com_nao_lidas(self):
        from escala.models import Escala
        MensagemDoCulto.objects.create(evento=self.evento, equipe=None, autor=self.joao, texto='oi')
        escala = Escala.objects.get(usuario=self.user, evento=self.evento)
        resp = navegador(self.user).get(f'/api/escala/minhas-escalas/{escala.pk}/')
        self.assertEqual(resp.context['chat']['nao_lidas'], 1)
        self.assertContains(resp, self.pagina)


class ComunicadosNoSiteTests(ComunicadoTestCase):
    def test_lider_escreve_pelo_site(self):
        cliente = navegador(self.lider)
        resp = cliente.get('/comunicados/novo/')
        self.assertEqual([d['rotulo'] for d in resp.context['destinos']], ['Equipe Recepção'])
        with self.captureOnCommitCallbacks(execute=True):
            resp = cliente.post('/comunicados/novo/', {
                'destino': f'equipe:{self.equipe.pk}', 'titulo': 'Ensaio', 'texto': 'Sábado às 16h.'})
        comunicado = Comunicado.objects.get()
        self.assertRedirects(resp, f'/comunicados/{comunicado.pk}/', fetch_redirect_response=False)
        self.assertEqual(comunicado.destinatarios.count(), 2)
        self.assertEqual(len(mail.outbox), 1)  # Pedro, sem app
        self.assertEqual(len(self.enviadas_para(self.mensagens()[0]['to'])), 1)  # Maria, com app

    def test_lider_nao_manda_para_outra_equipe_nem_para_todos(self):
        cliente = navegador(self.lider)
        for destino in (f'equipe:{self.som.pk}', 'todos:'):
            resp = cliente.post('/comunicados/novo/', {'destino': destino, 'titulo': 'X', 'texto': 'Y'})
            self.assertEqual(resp.status_code, 200)  # volta ao formulário com o erro
        self.assertFalse(Comunicado.objects.exists())

    def test_voluntario_nao_escreve_mas_le(self):
        self.assertEqual(navegador(self.user).get('/comunicados/novo/').status_code, 403)
        with self.captureOnCommitCallbacks(execute=True):
            self.enviar(self.lider)
        comunicado = Comunicado.objects.get()
        cliente = navegador(self.user)
        lista = cliente.get('/comunicados/')
        self.assertContains(lista, 'Novo')
        self.assertFalse(lista.context['pode_escrever'])
        self.assertEqual(lista.context['comunicados_nao_lidos'], 1)
        resp = cliente.get(f'/comunicados/{comunicado.pk}/')
        self.assertContains(resp, 'Ensaio sábado às 16h.')
        self.assertIsNotNone(DestinatarioDoComunicado.objects.get(usuario=self.user).lido_em)
        self.assertEqual(cliente.get('/comunicados/').context['comunicados_nao_lidos'], 0)
        # Quem não recebeu não abre.
        self.assertNotEqual(navegador(self.joao).get(f'/comunicados/{comunicado.pk}/').status_code, 200)

    def test_numeros_para_quem_mandou_sem_contar_o_email(self):
        self.enviar(self.lider)
        comunicado = Comunicado.objects.get()
        navegador(self.user).get(f'/comunicados/{comunicado.pk}/')   # Maria (app) abre
        navegador(self.pedro).get(f'/comunicados/{comunicado.pk}/')  # Pedro (e-mail) abre no site
        resp = navegador(self.lider).get(f'/comunicados/{comunicado.pk}/')
        self.assertEqual(resp.context['numeros'], '1 de 1 abriu · 1 por e-mail')
        self.assertEqual(navegador(self.lider).get('/comunicados/').context['enviados'][0].numeros,
                         '1 de 1 abriu · 1 por e-mail')
        api = self.como(self.lider).get(f'/api/v1/comunicados/{comunicado.pk}/').data
        self.assertEqual((api['lidos'], api['por_email']), (1, 1))
