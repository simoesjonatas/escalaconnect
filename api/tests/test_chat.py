"""Chat do culto: quem participa, mensagens, push agrupado, silenciar, apagar e limpeza."""
from datetime import timedelta

from django.utils import timezone

from api.models import Device
from equipe.models import Equipe, Lideranca
from escala.chat import apagar_conversas_antigas, avisar_mensagens_novas
from escala.models import Escala, Funcao, LeituraDoChat, MensagemDoCulto
from evento.models import Evento

from .test_conta import criar_usuario
from .test_lideranca import TOKEN_LIDER, LiderancaTestCase
from .test_push import OUTRO_TOKEN, TOKEN


class ChatTestCase(LiderancaTestCase):
    """Culto com Maria (Recepção, com app), João (Som, com app) e a líder Ana (Recepção, não escalada)."""

    def setUp(self):
        super().setUp()
        self.som = Equipe.objects.create(nome='Som')
        self.mesa = Funcao.objects.create(nome='Mesa', equipe=self.som)
        self.joao = criar_usuario(username='joao', cpf='11144477735', first_name='João')
        Escala.objects.create(usuario=self.joao, funcao=self.mesa, evento=self.evento)
        Device.objects.create(usuario=self.joao, expo_token=OUTRO_TOKEN, plataforma='ios')
        self.url = f'/api/v1/eventos/{self.evento.pk}/chat/'

    def escrever(self, usuario, texto, equipe=None, mencoes=None, resposta_a=None):
        corpo = {'texto': texto, 'equipe': equipe, 'resposta_a': resposta_a,
                 **({'mencoes': mencoes} if mencoes is not None else {})}
        with self.captureOnCommitCallbacks(execute=True):
            return self.como(usuario).post(f'{self.url}mensagens/', corpo, format='json')

    def avisos(self, token):
        return [(m['title'], m['body'], m['data']) for m in self.mensagens() if m['to'] == token]

    def ler(self, usuario, equipe=None):
        sufixo = f'?equipe={equipe}' if equipe else ''
        return self.como(usuario).get(f'{self.url}mensagens/{sufixo}')


class ConversasTests(ChatTestCase):
    def test_cada_um_ve_o_culto_e_as_suas_equipes(self):
        titulos = lambda u: [c['titulo'] for c in self.como(u).get(self.url).data['conversas']]  # noqa: E731
        self.assertEqual(titulos(self.user), ['Culto', 'Recepção'])
        self.assertEqual(titulos(self.joao), ['Culto', 'Som'])
        self.assertEqual(titulos(self.lider), ['Culto', 'Recepção'])  # líder da equipe, mesmo sem escala
        admin = criar_usuario(username='admin', cpf='98765432100', is_staff=True)
        self.assertEqual(titulos(admin), ['Culto'])

    def test_some_da_escala_depois_de_apagada(self):
        Evento.objects.filter(pk=self.evento.pk).update(
            data_inicio=timezone.now() - timedelta(days=8, hours=2), data_fim=timezone.now() - timedelta(days=8))
        self.assertEqual(self.como(self.user).get(self.url).status_code, 404)

    def test_quem_nao_serve_no_culto_nao_entra(self):
        de_fora = criar_usuario(username='pedro', cpf='12345678909')
        self.assertEqual(self.como(de_fora).get(self.url).status_code, 404)
        self.assertEqual(self.ler(de_fora).status_code, 404)
        self.assertEqual(self.ler(self.joao, equipe=self.equipe.pk).status_code, 404)  # Recepção não é do João
        self.assertEqual(self.escrever(self.joao, 'oi', equipe=self.equipe.pk).status_code, 404)


class MensagensTests(ChatTestCase):
    def test_escreve_le_e_marca_como_lida(self):
        self.assertEqual(self.escrever(self.user, '  Chego às 18h  ').status_code, 201)
        self.escrever(self.lider, 'Combinado')
        resumo = self.como(self.joao).get(self.url).data['conversas'][0]
        self.assertEqual(resumo['nao_lidas'], 2)
        dados = self.ler(self.joao).data
        self.assertTrue(dados['aberta'])
        self.assertEqual([(m['autor']['nome'], m['rotulo'], m['texto'], m['minha'], m['pode_apagar'])
                          for m in dados['mensagens']],
                         [('Maria Silva', 'Recepção', 'Chego às 18h', False, False),
                          ('Ana Líder', 'Líder · Recepção', 'Combinado', False, False)])
        self.assertEqual(self.como(self.joao).get(self.url).data['conversas'][0]['nao_lidas'], 0)

    def test_conversa_da_equipe_mostra_a_funcao_e_fica_separada(self):
        self.escrever(self.user, 'Só a Recepção vê', equipe=self.equipe.pk)
        self.assertEqual([m['rotulo'] for m in self.ler(self.lider, equipe=self.equipe.pk).data['mensagens']], ['Porta'])
        self.assertEqual(self.ler(self.joao).data['mensagens'], [])

    def test_depois_do_culto_fica_so_para_leitura(self):
        self.escrever(self.user, 'Antes')
        Evento.objects.filter(pk=self.evento.pk).update(
            data_inicio=timezone.now() - timedelta(hours=3), data_fim=timezone.now() - timedelta(hours=1))
        resp = self.escrever(self.user, 'Depois')
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'chat_fechado'))
        dados = self.ler(self.user).data
        self.assertFalse(dados['aberta'])
        self.assertEqual([m['texto'] for m in dados['mensagens']], ['Antes'])

    def test_mensagem_vazia_nao_vale(self):
        self.assertEqual(self.escrever(self.user, '   ').status_code, 400)


class ApagarTests(ChatTestCase):
    def test_quem_escreveu_e_lider_apagam_os_outros_nao(self):
        uma = self.escrever(self.user, 'Uma').data['id']
        outra = self.escrever(self.user, 'Outra').data['id']
        self.assertEqual(self.como(self.joao).delete(f'/api/v1/chat/mensagens/{uma}/').status_code, 400)
        self.assertTrue(self.ler(self.lider).data['mensagens'][0]['pode_apagar'])
        self.assertEqual(self.como(self.lider).delete(f'/api/v1/chat/mensagens/{uma}/').status_code, 204)
        self.assertEqual(self.como(self.user).delete(f'/api/v1/chat/mensagens/{outra}/').status_code, 204)
        self.assertFalse(MensagemDoCulto.objects.exists())

    def test_limpeza_apaga_as_conversas_7_dias_depois_do_culto(self):
        self.escrever(self.user, 'Velha')
        recente = Evento.objects.create(nome='Recente', data_inicio=timezone.now() - timedelta(days=6, hours=2),
                                        data_fim=timezone.now() - timedelta(days=6))
        MensagemDoCulto.objects.create(evento=recente, autor=self.user, texto='Fica')
        Evento.objects.filter(pk=self.evento.pk).update(
            data_inicio=timezone.now() - timedelta(days=8, hours=2), data_fim=timezone.now() - timedelta(days=8))
        self.assertEqual(apagar_conversas_antigas(), 1)
        self.assertEqual(list(MensagemDoCulto.objects.values_list('texto', flat=True)), ['Fica'])
        self.assertFalse(LeituraDoChat.objects.filter(evento=self.evento).exists())


class AvisoTests(ChatTestCase):
    def avisar(self):
        with self.captureOnCommitCallbacks(execute=True):
            return avisar_mensagens_novas(self.evento.pk, None)

    def voltar_o_relogio(self, usuario, minutos=16):
        LeituraDoChat.objects.filter(usuario=usuario).update(
            avisada_em=timezone.now() - timedelta(minutes=minutos))

    def test_avisa_os_outros_participantes_e_nao_quem_escreveu(self):
        self.escrever(self.user, 'Chego às 18h')
        ((titulo, corpo, dados),) = self.avisos(OUTRO_TOKEN)
        self.assertTrue(titulo.startswith('Chat do culto · Culto, '))
        self.assertEqual(corpo, 'Maria Silva: Chego às 18h')
        self.assertEqual((dados['tipo'], dados['evento_id'], dados['equipe_id']), ('chat', self.evento.pk, None))
        self.assertEqual(len(self.avisos(TOKEN_LIDER)), 1)
        self.assertEqual(self.avisos(TOKEN), [])

    def test_conversa_da_equipe_avisa_so_a_equipe(self):
        self.escrever(self.user, 'Recado', equipe=self.equipe.pk)
        ((titulo, _, dados),) = self.avisos(TOKEN_LIDER)
        self.assertTrue(titulo.startswith('Chat da equipe Recepção · Culto, '))
        self.assertEqual(dados['equipe_id'], self.equipe.pk)
        self.assertEqual(self.avisos(OUTRO_TOKEN), [])

    def test_agrupa_no_maximo_um_aviso_a_cada_15_minutos(self):
        self.escrever(self.user, 'Primeira')
        self.escrever(self.user, 'Segunda')
        self.escrever(self.lider, 'Terceira')
        self.assertEqual([c for _, c, _ in self.avisos(OUTRO_TOKEN)], ['Maria Silva: Primeira'])
        self.voltar_o_relogio(self.joao)
        self.avisar()
        self.assertEqual([c for _, c, _ in self.avisos(OUTRO_TOKEN)],
                         ['Maria Silva: Primeira', '2 mensagens novas · Ana Líder: Terceira'])

    def test_quem_ja_leu_nao_e_avisado(self):
        self.escrever(self.user, 'Primeira')
        self.escrever(self.user, 'Segunda')
        self.ler(self.joao)
        self.voltar_o_relogio(self.joao)
        self.avisar()
        self.assertEqual(len(self.avisos(OUTRO_TOKEN)), 1)

    def test_silenciar_desliga_so_para_quem_pediu(self):
        resp = self.como(self.joao).post(f'{self.url}silenciar/', {'silenciada': True}, format='json')
        self.assertTrue(resp.data['silenciada'])
        self.escrever(self.user, 'Oi')
        self.assertEqual(self.avisos(OUTRO_TOKEN), [])
        self.assertEqual(len(self.avisos(TOKEN_LIDER)), 1)
        self.assertTrue(self.ler(self.joao).data['silenciada'])
        self.como(self.joao).post(f'{self.url}silenciar/', {'silenciada': False}, format='json')
        self.voltar_o_relogio(self.joao)
        self.escrever(self.user, 'De novo')
        self.assertEqual([c for _, c, _ in self.avisos(OUTRO_TOKEN)], ['Maria Silva: De novo'])

    def test_lider_de_outra_equipe_nao_e_avisado(self):
        outra = Equipe.objects.create(nome='Mídia')
        lider_midia = criar_usuario(username='bia', cpf='15350946056', first_name='Bia')
        Lideranca.objects.create(usuario=lider_midia, equipe=outra)
        Device.objects.create(usuario=lider_midia, expo_token='ExponentPushToken[dddddddddddddddddddddd]',
                              plataforma='ios')
        self.escrever(self.user, 'Oi')
        self.assertEqual(self.avisos('ExponentPushToken[dddddddddddddddddddddd]'), [])


class MencaoTests(ChatTestCase):
    def test_marcado_recebe_na_hora_mesmo_silenciado_e_dentro_do_intervalo(self):
        self.escrever(self.user, 'Primeira')  # João avisado agora: começa o intervalo de 15 min
        self.como(self.joao).post(f'{self.url}silenciar/', {'silenciada': True}, format='json')
        resp = self.escrever(self.user, '@João leva o cabo?', mencoes=[self.joao.pk])
        self.assertEqual(resp.data['mencoes'], [{'id': self.joao.pk, 'nome': 'João'}])
        titulos = [(t, c) for t, c, _ in self.avisos(OUTRO_TOKEN)]
        self.assertEqual(titulos[-1], ('Maria Silva mencionou você',
                                       titulos[-1][1].split(': ', 1)[0] + ': @João leva o cabo?'))
        self.assertTrue(titulos[-1][1].startswith('Chat do culto · Culto, '))
        self.assertEqual(len(titulos), 2)

    def test_mensagem_que_marcou_nao_entra_no_aviso_agrupado(self):
        self.escrever(self.user, '@João leva o cabo?', mencoes=[self.joao.pk])
        self.assertEqual([t for t, _, _ in self.avisos(OUTRO_TOKEN)], ['Maria Silva mencionou você'])
        self.escrever(self.lider, 'Outra')
        self.assertEqual([c for _, c, _ in self.avisos(OUTRO_TOKEN)][-1], 'Ana Líder: Outra')
        # A líder (não marcada) recebeu o agrupado normal da primeira.
        self.assertEqual([c for _, c, _ in self.avisos(TOKEN_LIDER)], ['Maria Silva: @João leva o cabo?'])

    def test_so_marca_quem_participa_da_conversa(self):
        resp = self.escrever(self.user, '@João', equipe=self.equipe.pk, mencoes=[self.joao.pk])  # João é do Som
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'mencao_invalida'))
        self.assertFalse(MensagemDoCulto.objects.exists())

    def test_lista_quem_da_para_marcar(self):
        pessoas = self.ler(self.user).data['pessoas']
        self.assertEqual([(p['nome'], p['rotulo']) for p in pessoas],
                         [('Ana Líder', 'Líder · Recepção'), ('João', 'Som')])


class RespostaTests(ChatTestCase):
    def test_resposta_cita_a_original_e_avisa_quem_escreveu_mesmo_silenciado(self):
        original = self.escrever(self.joao, 'Alguém leva o cabo?').data['id']
        self.como(self.joao).post(f'{self.url}silenciar/', {'silenciada': True}, format='json')
        resp = self.escrever(self.user, 'Levo sim', resposta_a=original)
        self.assertEqual(resp.data['resposta_a'], {'id': original, 'texto': 'Alguém leva o cabo?',
                                                   'autor': {'id': self.joao.pk, 'nome': 'João'}})
        ((titulo, corpo, _),) = self.avisos(OUTRO_TOKEN)
        self.assertEqual(titulo, 'Maria Silva respondeu você')
        self.assertTrue(corpo.endswith(': Levo sim'))
        self.assertEqual(self.ler(self.lider).data['mensagens'][-1]['resposta_a']['id'], original)

    def test_marcado_e_respondido_recebe_um_aviso_so(self):
        original = self.escrever(self.joao, 'Alguém leva o cabo?').data['id']
        self.escrever(self.user, '@João levo', resposta_a=original, mencoes=[self.joao.pk])
        self.assertEqual([t for t, _, _ in self.avisos(OUTRO_TOKEN)], ['Maria Silva mencionou você'])

    def test_responder_a_si_mesmo_nao_avisa_e_nao_responde_outra_conversa(self):
        minha = self.escrever(self.user, 'Chego 18h').data['id']
        self.escrever(self.user, 'Quer dizer, 18h30', resposta_a=minha)
        self.assertEqual(self.avisos(TOKEN), [])
        da_equipe = self.escrever(self.user, 'Só a Recepção', equipe=self.equipe.pk).data['id']
        resp = self.escrever(self.user, 'Oi', resposta_a=da_equipe)  # conversa do culto
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'resposta_invalida'))

    def test_apagada_a_original_some_a_citacao(self):
        original = self.escrever(self.joao, 'Alguém leva o cabo?').data['id']
        self.escrever(self.user, 'Levo sim', resposta_a=original)
        self.como(self.joao).delete(f'/api/v1/chat/mensagens/{original}/')
        self.assertIsNone(self.ler(self.user).data['mensagens'][-1]['resposta_a'])


class BloquearTests(ChatTestCase):
    def test_admin_bloqueia_e_ninguem_escreve_ate_desbloquear(self):
        admin = criar_usuario(username='admin', cpf='98765432100', is_staff=True)
        self.assertTrue(self.como(admin).get(self.url).data['pode_bloquear'])
        resp = self.como(admin).post(f'{self.url}bloquear/', {'bloqueado': True}, format='json')
        self.assertEqual(resp.data, {'bloqueado': True})
        self.assertTrue(self.ler(self.user).data['bloqueado'])
        self.assertTrue(self.como(self.user).get(self.url).data['bloqueado'])
        for quem, equipe in ((self.user, None), (self.lider, self.equipe.pk), (admin, None)):
            resp = self.escrever(quem, 'oi', equipe=equipe)
            self.assertEqual((resp.status_code, resp.data['code']), (400, 'chat_bloqueado'))
        self.como(admin).post(f'{self.url}bloquear/', {'bloqueado': False}, format='json')
        self.assertEqual(self.escrever(self.user, 'oi').status_code, 201)

    def test_so_o_admin_bloqueia(self):
        self.assertFalse(self.como(self.lider).get(self.url).data['pode_bloquear'])
        resp = self.como(self.lider).post(f'{self.url}bloquear/', {'bloqueado': True}, format='json')
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'sem_permissao'))
        self.evento.refresh_from_db()
        self.assertFalse(self.evento.chat_bloqueado)
