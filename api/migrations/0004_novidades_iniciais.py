"""Primeiras novidades: o que chegou ao app e ao site desde o fim de outubro (editáveis no admin)."""
from datetime import date

from django.db import migrations

TODOS, LIDERES = 'todos', 'lideres'

NOVIDADES = [
    (date(2026, 10, 26), TODOS, 'Vagas em aberto',
     'Vagas da sua equipe sem ninguém aparecem no Início e no Calendário. Toque em "Quero servir" para se oferecer.'),
    (date(2026, 10, 27), TODOS, 'Esqueci minha senha',
     'Dá para recuperar a senha pelo próprio app, na tela de entrada.'),
    (date(2026, 10, 27), TODOS, 'Quem serve comigo e Meu histórico',
     'Na tela da escala você vê quem serve com você. Em Perfil → Meu histórico ficam as suas últimas escalas.'),
    (date(2026, 10, 29), TODOS, 'Vários dias da semana de uma vez',
     'Ao registrar disponibilidade, filtre por vários dias da semana juntos (ex.: todo sábado e domingo) e marque todos.'),
    (date(2026, 10, 31), TODOS, 'Cancelar impedimento',
     'Mudou de ideia? Abra a escala e cancele o impedimento enquanto a liderança ainda não decidiu.'),
    (date(2026, 11, 4), TODOS, 'Tour do app',
     'Um passeio rápido pelas abas do app. Para ver de novo: Perfil → Ver o tour do app.'),
    (date(2026, 11, 4), TODOS, 'Quem serviu nos eventos passados',
     'No Calendário, toque num evento que já passou para ver quem serviu em cada equipe.'),
    (date(2026, 11, 5), TODOS, 'Face ID ou digital',
     'Em Perfil você liga o Face ID ou a digital para abrir o app. Também dá para criar conta e excluir a conta pelo app.'),
    (date(2026, 11, 9), TODOS, 'Aviso de notificações desligadas',
     'Se as notificações do app estiverem desligadas, o Início avisa e ajuda a ligar. É por elas que chegam os lembretes.'),
    (date(2026, 11, 23), TODOS, 'Lembrete por e-mail',
     'Sem as notificações do app, o pedido para confirmar a escala chega por e-mail: 3 dias antes e na véspera.'),
    (date(2026, 12, 2), TODOS, 'Disponibilidade por equipe',
     'Está em mais de uma equipe? Ao registrar sua disponibilidade, escolha para quais equipes ela vale. '
     'A escolha fica guardada para a próxima vez.'),
    (date(2026, 12, 2), TODOS, 'Novidades',
     'Aqui você acompanha o que mudou no app e no site. Fica em Perfil → Novidades.'),

    (date(2026, 10, 31), LIDERES, 'Quem pode substituir',
     'Antes de aprovar um impedimento ou uma troca, veja quem pode substituir e escale na hora.'),
    (date(2026, 11, 3), LIDERES, 'Ferramentas do líder no app',
     'Criar evento, gerar em massa, funções em eventos, escala em PDF e gerenciar equipe: Liderança → Cultos → Ferramentas.'),
    (date(2026, 11, 9), LIDERES, 'Escala fixa',
     'Configure uma vez quem serve em cada culto e o sistema preenche os cultos sozinho. App: Liderança → Escala fixa.'),
    (date(2026, 11, 12), LIDERES, 'Pendências mais limpas',
     'As ofertas "Quer servir" saíram das Pendências e ficam na aba Vagas, no filtro "Querem servir".'),
    (date(2026, 11, 12), LIDERES, 'Dias que a pessoa marcou',
     'Veja os dias em que alguém marcou que pode ou se ofereceu, e escale direto. '
     'App: Gerenciar equipe → toque no integrante. Site: Integrantes → Dias que marcou.'),
    (date(2026, 11, 23), LIDERES, 'Menos avisos de "Quer servir"',
     'Você só é avisado de ofertas para cultos dos próximos 7 dias, e várias ofertas seguidas viram uma notificação só.'),
    (date(2026, 12, 2), LIDERES, 'Quem marcou só para outras equipes',
     'Em Disponibilidade da equipe aparece quem marcou só para outras equipes. Essas pessoas não recebem o pedido '
     'de disponibilidade da sua equipe.'),
    (date(2026, 12, 2), LIDERES, 'Pedido de disponibilidade só para quem falta',
     'Quem já quer servir numa vaga ou já está escalado na sua equipe no mês não recebe mais o pedido. '
     'Em Disponibilidade da equipe essas pessoas aparecem em "Marcaram ou querem servir" e "Já escalados".'),
]


def criar(apps, schema_editor):
    Novidade = apps.get_model('api', 'Novidade')
    if Novidade.objects.exists():
        return
    # Da mais antiga para a mais nova: o id cresce com a data (é ele que marca o que já foi visto).
    # No mesmo dia, as de liderança antes; "Novidades" por último, para ser a mais nova de todos.
    def ordem(novidade):
        data, publico, titulo, _ = novidade
        return data, publico == TODOS, titulo == 'Novidades'

    for data, publico, titulo, texto in sorted(NOVIDADES, key=ordem):
        Novidade.objects.create(data=data, publico=publico, titulo=titulo, texto=texto)


class Migration(migrations.Migration):
    dependencies = [('api', '0003_novidades')]
    operations = [migrations.RunPython(criar, migrations.RunPython.noop)]
