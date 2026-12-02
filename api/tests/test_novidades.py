"""Novidades: lista no app e no site, "nova" até a pessoa ver, e as só de liderança para quem lidera."""
from datetime import date

from django.urls import reverse

from api.models import Novidade
from equipe.models import Equipe, Lideranca

from .test_conta import ApiTestCase, criar_usuario


class NovidadesTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        Novidade.objects.all().delete()  # as iniciais (migração) ficam fora destes testes
        self.voluntario = criar_usuario()
        self.lider = criar_usuario(username='lider', cpf='39053344705')
        Lideranca.objects.create(usuario=self.lider, equipe=Equipe.objects.create(nome='Som'))
        self.antiga = Novidade.objects.create(data=date(2026, 11, 1), titulo='Tour do app', texto='Perfil → Ver o tour.')
        self.de_lider = Novidade.objects.create(data=date(2026, 11, 9), titulo='Escala fixa', texto='Liderança → Escala fixa.',
                                                publico=Novidade.PUBLICO_LIDERES)
        self.nova = Novidade.objects.create(data=date(2026, 11, 27), titulo='Disponibilidade por equipe', texto='Escolha.')

    def lista(self, usuario):
        self.autenticar(usuario)
        return self.client.get('/api/v1/novidades/').data

    def test_voluntario_nao_ve_as_de_lideranca(self):
        dados = self.lista(self.voluntario)
        self.assertEqual([n['titulo'] for n in dados['novidades']], ['Disponibilidade por equipe', 'Tour do app'])
        self.assertEqual(dados['nao_vistas'], 2)
        self.assertEqual(dados['novidades'][0], {
            'id': self.nova.pk, 'titulo': 'Disponibilidade por equipe', 'texto': 'Escolha.', 'data': '2026-11-27',
            'so_lideres': False, 'nova': True})

    def test_lider_ve_todas(self):
        dados = self.lista(self.lider)
        self.assertEqual(len(dados['novidades']), 3)
        self.assertTrue(dados['novidades'][1]['so_lideres'])

    def test_vistas_deixam_de_ser_novas_ate_chegar_outra(self):
        self.autenticar(self.voluntario)
        inicio = self.client.get('/api/v1/home/').data
        self.assertEqual(inicio['novidades_nao_vistas'], 2)
        self.assertEqual(inicio['novidade'], {'id': self.nova.pk, 'titulo': 'Disponibilidade por equipe', 'data': '2026-11-27'})

        self.assertEqual(self.client.post('/api/v1/novidades/vistas/').data, {'nao_vistas': 0})
        inicio = self.client.get('/api/v1/home/').data
        self.assertEqual((inicio['novidades_nao_vistas'], inicio['novidade']), (0, None))
        self.assertFalse(any(n['nova'] for n in self.client.get('/api/v1/novidades/').data['novidades']))

        Novidade.objects.create(data=date(2026, 12, 1), titulo='Chat do culto', texto='Converse com quem serve.')
        self.assertEqual(self.client.get('/api/v1/home/').data['novidade']['titulo'], 'Chat do culto')

    def test_escondida_nao_aparece(self):
        self.nova.publicada = False
        self.nova.save()
        self.assertEqual([n['titulo'] for n in self.lista(self.voluntario)['novidades']], ['Tour do app'])

    def test_site_mostra_e_marca_como_vistas(self):
        self.client.force_login(self.voluntario)
        inicio = self.client.get(reverse('base_page'))
        self.assertContains(inicio, 'class="menu-badge"')
        pagina = self.client.get(reverse('novidades'))
        self.assertContains(pagina, 'Disponibilidade por equipe')
        self.assertContains(pagina, '>Nova<', count=2)
        self.assertNotContains(pagina, 'Escala fixa')
        self.assertNotContains(self.client.get(reverse('base_page')), 'class="menu-badge"')
        self.assertNotContains(self.client.get(reverse('novidades')), '>Nova<')
