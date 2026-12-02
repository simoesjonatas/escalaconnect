"""Disponibilidade escolhida por equipe: quem está em várias equipes pode marcar só para algumas."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from disponivel.models import Disponivel
from equipe.models import Equipe, Lideranca, MembrosEquipe
from escala.models import Escala, Funcao
from escala.services import com_dias_escolhidos, escolhas_da_pessoa
from escala.utils import usuarios_disponiveis_para_evento
from evento.models import Evento

from .test_lideranca import LiderancaTestCase


class DisponibilidadePorEquipeTests(LiderancaTestCase):
    """`self.user` (Maria) está na Recepção (self.equipe) e no Som; `self.lider` lidera as duas."""

    def setUp(self):
        super().setUp()
        self.som = Equipe.objects.create(nome='Som')
        MembrosEquipe.objects.create(usuario=self.user, equipe=self.som, aprovado=True)
        Lideranca.objects.create(usuario=self.lider, equipe=self.som)
        inicio = timezone.localtime() + timedelta(days=10)
        self.culto = Evento.objects.create(nome='Culto de Domingo', data_inicio=inicio, data_fim=inicio + timedelta(hours=2))
        self.vaga_porta = Escala.objects.create(funcao=self.funcao, evento=self.culto)
        self.vaga_som = Escala.objects.create(funcao=Funcao.objects.create(nome='Mesa', equipe=self.som), evento=self.culto)
        self.autenticar(self.user)

    def marcar(self, **dados):
        return self.client.post('/api/v1/disponibilidades/por-evento/', {'evento_ids': [self.culto.pk], **dados},
                                format='json')

    def dias(self, equipes):
        """escolhas_da_pessoa só deste culto (a base já tem Maria escalada em outro)."""
        return [e for e in escolhas_da_pessoa(self.user, equipes) if e['evento'] == self.culto]

    def disponivel_em(self, equipe):
        return self.user.pk in usuarios_disponiveis_para_evento(equipe, self.culto)

    def test_so_para_uma_equipe(self):
        self.assertEqual(self.marcar(equipe_ids=[self.som.pk]).data, {'criados': 1})
        (item,) = self.client.get('/api/v1/disponibilidades/').data
        self.assertEqual(item['equipes'], [{'id': self.som.pk, 'nome': 'Som'}])
        self.assertTrue(self.disponivel_em(self.som))
        self.assertFalse(self.disponivel_em(self.equipe))

    def test_sem_escolha_ou_com_todas_vale_para_todas(self):
        self.marcar()  # app 1.0.0 não manda equipe_ids
        self.assertTrue(self.disponivel_em(self.som) and self.disponivel_em(self.equipe))
        Disponivel.objects.all().delete()
        self.marcar(equipe_ids=[self.som.pk, self.equipe.pk])
        (item,) = self.client.get('/api/v1/disponibilidades/').data
        self.assertEqual(item['equipes'], [])  # todas: inclusive equipes em que entrar depois
        self.assertTrue(self.disponivel_em(self.som) and self.disponivel_em(self.equipe))

    def test_equipe_de_que_nao_participa_e_recusada(self):
        outra = Equipe.objects.create(nome='Louvor')
        resp = self.marcar(equipe_ids=[outra.pk])
        self.assertEqual((resp.status_code, resp.data['code']), (400, 'equipe_invalida'))
        self.assertFalse(Disponivel.objects.exists())

    def test_mudar_as_equipes_depois(self):
        self.marcar(equipe_ids=[self.som.pk])
        disp = Disponivel.objects.get()
        resp = self.client.patch(f'/api/v1/disponibilidades/{disp.pk}/', {'equipe_ids': [self.equipe.pk]}, format='json')
        self.assertEqual(resp.data['equipes'], [{'id': self.equipe.pk, 'nome': 'Recepção'}])
        self.assertTrue(self.disponivel_em(self.equipe))
        self.assertFalse(self.disponivel_em(self.som))

    def test_indisponibilidade_nao_tem_equipe(self):
        inicio = self.culto.data_inicio + timedelta(days=1)
        resp = self.client.post('/api/v1/indisponibilidades/', {
            'data_inicio': inicio.isoformat(), 'data_fim': (inicio + timedelta(hours=1)).isoformat(),
            'equipe_ids': [self.som.pk]}, format='json')
        self.assertEqual((resp.status_code, resp.data['equipes']), (201, []))

    def test_lider_ve_quem_escolheu_outras_equipes(self):
        self.escala.delete()  # a da base é da Recepção e cai no mesmo mês: contaria como "já escalada"
        self.marcar(equipe_ids=[self.som.pk])
        mes = timezone.localtime(self.culto.data_inicio)
        url = f'/api/v1/lider/disponibilidade/?ano={mes.year}&mes={mes.month}&equipe='
        recepcao = self.como(self.lider).get(url + str(self.equipe.pk)).data
        # Não falta marcar (não recebe o pedido) nem aparece como disponível para a Recepção.
        self.assertEqual([p['nome'] for p in recepcao['so_outras_equipes']], ['Maria Silva'])
        self.assertEqual((recepcao['faltantes'], recepcao['marcaram']), ([], []))
        som = self.client.get(url + str(self.som.pk)).data
        self.assertEqual(([p['nome'] for p in som['marcaram']], som['so_outras_equipes']), (['Maria Silva'], []))

    def test_vaga_e_dias_da_pessoa_respeitam_a_escolha(self):
        self.marcar(equipe_ids=[self.som.pk])
        def candidata_na_vaga(vaga):
            dados = self.como(self.lider).get(f'/api/v1/lider/vagas/{vaga.pk}/').data
            (maria,) = [c for c in dados['candidatos'] if c['nome'] == 'Maria Silva']
            return maria['disponivel'], dados['vaga']['disponiveis']
        self.assertEqual(candidata_na_vaga(self.vaga_porta), (False, 0))
        self.assertEqual(candidata_na_vaga(self.vaga_som), (True, 1))
        (escolha,) = self.dias([self.som, self.equipe])
        self.assertTrue(escolha['disponivel'])
        self.assertEqual([v.pk for v in escolha['vagas']], [self.vaga_som.pk])  # a vaga da Recepção fica de fora
        self.assertEqual(com_dias_escolhidos([self.user.pk], [self.equipe]), set())
        self.assertEqual(com_dias_escolhidos([self.user.pk], [self.som]), {self.user.pk})

    def test_so_para_outra_equipe_sem_vaga_dela_nao_aparece_nos_dias(self):
        self.marcar(equipe_ids=[self.som.pk])
        self.assertEqual(self.dias([self.equipe]), [])

    def test_site_registra_para_as_equipes_marcadas(self):
        self.client.force_login(self.user)
        pagina = self.client.get(reverse('registrar_disponibilidade_evento'))
        self.assertContains(pagina, 'Para quais equipes?')
        self.client.post(reverse('processar_disponibilidade_evento'), {
            'event_ids': [self.culto.pk], 'escolher_equipes': '1', 'equipe_ids': [self.som.pk]})
        self.assertEqual(list(Disponivel.objects.get().equipes.all()), [self.som])
        lista = self.client.get(reverse('lista_disponivel'))
        self.assertContains(lista, 'Só para: Som')

    def test_site_exige_uma_equipe(self):
        self.client.force_login(self.user)
        self.client.post(reverse('processar_disponibilidade_evento'), {
            'event_ids': [self.culto.pk], 'escolher_equipes': '1'})
        self.assertFalse(Disponivel.objects.exists())

    def test_quem_esta_em_uma_equipe_so_nao_ve_a_escolha(self):
        MembrosEquipe.objects.filter(usuario=self.user, equipe=self.som).delete()
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse('registrar_disponibilidade_evento')), 'Para quais equipes?')
