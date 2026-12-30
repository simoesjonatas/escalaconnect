"""Textos das notificações push: título curto (o que aconteceu) e corpo (quando/onde).

Pensados para serem entendidos com a tela bloqueada. Quem já confirmou a escala
nunca recebe tom de cobrança; o "falta confirmar" aparece só para quem não confirmou.
Cada função devolve (titulo, corpo). O e-mail tem textos próprios e não usa este módulo.
"""
from datetime import timedelta

from django.utils import formats, timezone


def _hora(dt):
    return formats.date_format(timezone.localtime(dt), 'H:i')


def _dia(dt):
    """'hoje', 'amanhã' ou 'dom 25/10', no fuso local."""
    data = timezone.localtime(dt).date()
    hoje = timezone.localdate()
    if data == hoje:
        return 'hoje'
    if data == hoje + timedelta(days=1):
        return 'amanhã'
    return formats.date_format(data, 'D d/m').lower()


def _quando(dt):
    """'amanhã, 19:30' ou 'dom 25/10, 09:45'."""
    return f'{_dia(dt)}, {_hora(dt)}'


def _nome(usuario):
    return usuario.get_full_name() or usuario.username


def nome_da_equipe(nome):
    """'equipe Recepção', sem repetir quando o nome já começa com "Equipe"."""
    return nome if nome.lower().startswith('equipe') else f'equipe {nome}'


# ── Para o voluntário ──

def escalado(escala):
    evento = escala.evento
    return 'Você foi escalado 🙌', f'{evento.nome} · {_quando(evento.data_inicio)}'


def pedido_de_confirmacao(escala):
    evento = escala.evento
    return 'Confirma sua escala?', f'{evento.nome} · {_quando(evento.data_inicio)} · {escala.funcao.nome}'


def lembrete_da_escala(escala):
    """Lembrete da véspera ou do dia; o texto muda conforme a pessoa já confirmou ou não."""
    evento = escala.evento
    dia, hora = _dia(evento.data_inicio), _hora(evento.data_inicio)
    dia_titulo = dia.capitalize() if dia in ('hoje', 'amanhã') else f'No {dia}'
    if not escala.confirmada:
        return f'{dia_titulo} você serve às {hora}', f'{evento.nome} · toque para confirmar'
    if dia == 'amanhã':
        return 'Amanhã é dia de servir 💚', f'{evento.nome} · {hora} · {escala.funcao.nome}'
    return f'{dia_titulo} você serve às {hora} 💚', f'{evento.nome} · {escala.funcao.nome}'


def ultima_chamada(escala):
    """Poucas horas antes, só para quem ainda não confirmou."""
    evento = escala.evento
    return f'Sua escala começa às {_hora(evento.data_inicio)}', f'{evento.nome} · falta só confirmar sua presença'


def impedimento_aceito(escala):
    return 'Impedimento aceito', f'Você saiu da escala de {_dia(escala.evento.data_inicio)}. Obrigado por avisar!'


def troca_aprovada(escala):
    return 'Troca aprovada', f'Você saiu da escala de {_dia(escala.evento.data_inicio)}'


def substituido(escala):
    """Ainda não tinha confirmado e o líder colocou outra pessoa no lugar."""
    return 'Mudança na sua escala', f'A liderança colocou outra pessoa em {escala.funcao.nome} · {_dia(escala.evento.data_inicio)}'


def tirado_da_escala(escala):
    """O líder tirou a pessoa e deixou a vaga em aberto."""
    return 'Mudança na sua escala', f'A liderança tirou você de {escala.funcao.nome} · {_dia(escala.evento.data_inicio)}'


def funcao_excluida(escala):
    """O líder excluiu do culto a função em que a pessoa estava escalada."""
    return ('Mudança na sua escala',
            f'{escala.funcao.nome} saiu de {escala.evento.nome} · {_dia(escala.evento.data_inicio)}: '
            'você não está mais escalado')


def pedido_recusado(escala):
    return 'Você continua escalado', f'A liderança não aprovou o pedido para {_dia(escala.evento.data_inicio)}'


def escala_fixa(escalas):
    """A escala fixa da equipe preencheu vários cultos de uma vez: um aviso só, com o resumo."""
    escalas = sorted(escalas, key=lambda e: e.evento.data_inicio)
    if len(escalas) == 1:
        return escalado(escalas[0])
    meses = []
    for escala in escalas:
        mes = formats.date_format(timezone.localtime(escala.evento.data_inicio), 'F').lower()
        if mes not in meses:
            meses.append(mes)
    periodo = ' e '.join(meses) if len(meses) <= 2 else f'{meses[0]} a {meses[-1]}'
    funcoes = ', '.join(dict.fromkeys(e.funcao.nome for e in escalas))
    return 'Você está na escala fixa 🙌', f'{len(escalas)} cultos em {periodo} · {funcoes}'


def saiu_da_escala_fixa(escalas):
    """O líder mudou a escala fixa e a pessoa não serve mais nesses cultos (ainda não tinha confirmado)."""
    escalas = sorted(escalas, key=lambda e: e.evento.data_inicio)
    if len(escalas) == 1:
        return 'Sua escala mudou', f'Você não serve mais em {_dia(escalas[0].evento.data_inicio)} · {escalas[0].funcao.nome}'
    return 'Sua escala mudou', f'Você não serve mais em {len(escalas)} cultos da escala fixa'


def entrada_na_equipe(equipe):
    return 'Boas-vindas à equipe! 🙌', f'Agora você faz parte da {nome_da_equipe(equipe.nome)}'


def pedido_de_disponibilidade(primeiro_dia_do_mes):
    mes = formats.date_format(primeiro_dia_do_mes, 'F').lower()
    return 'Quando você pode servir?', f'Marque seus dias de {mes}'


# ── Para o líder ──

def lider_impedimento(desistencia):
    escala = desistencia.escala
    return (
        'Impedimento na escala',
        f'{_nome(desistencia.usuario)} · {_quando(escala.evento.data_inicio)} · {escala.funcao.nome}',
    )


def lider_troca(troca):
    escala = troca.escala_origem
    return 'Pedido de troca', f'{_nome(troca.solicitante)} · {_quando(escala.evento.data_inicio)} · {escala.funcao.nome}'


def lider_candidatura(membro):
    return 'Nova candidatura', f'{_nome(membro.usuario)} quer entrar na {nome_da_equipe(membro.equipe.nome)}'


def lider_ofertas(evento, quantas):
    """Várias ofertas para o mesmo culto, num aviso só."""
    pessoas = '1 pessoa quer servir' if quantas == 1 else f'{quantas} pessoas querem servir'
    return pessoas, f'{evento.nome} · {_quando(evento.data_inicio)}'


def lider_ofertas_em_cultos(ofertas):
    """Ofertas em vários cultos, que chegaram juntas: 'Zenas Rita quer servir' · '6 cultos · dom 13/12 a dom 27/12'."""
    pessoas = {o.candidato_id: o.candidato for o in ofertas}
    datas = sorted({o.escala.evento_id: o.escala.evento.data_inicio for o in ofertas}.values())
    if len(pessoas) == 1:
        titulo = f'{_nome(next(iter(pessoas.values())))} quer servir'
    else:
        titulo = f'{len(pessoas)} pessoas querem servir'
    periodo = _dia(datas[0]) if _dia(datas[0]) == _dia(datas[-1]) else f'{_dia(datas[0])} a {_dia(datas[-1])}'
    return titulo, f'{len(datas)} cultos · {periodo}'


def lider_oferta(ofertas):
    """Uma pessoa se ofereceu num culto, em uma ou mais vagas: 'Zenas Rita · dom 13/12, 09:45 · Câmera 1 e Câmera 2'."""
    escala = ofertas[0].escala
    funcoes = list(dict.fromkeys(o.escala.funcao.nome for o in ofertas))
    nomes = funcoes[0] if len(funcoes) == 1 else f"{', '.join(funcoes[:-1])} e {funcoes[-1]}"
    titulo = 'Voluntário para a vaga' if len(ofertas) == 1 else 'Voluntário para as vagas'
    return titulo, f'{_nome(ofertas[0].candidato)} · {_quando(escala.evento.data_inicio)} · {nomes}'


def _quantas_querem(pessoas):
    return '' if not pessoas else (' · 1 quer servir' if pessoas == 1 else f' · {pessoas} querem servir')


def lider_vagas_do_culto(vagas, pessoas_que_ofereceram=0):
    """Vagas ainda abertas num culto: '2 vagas abertas amanhã' · 'Culto de Domingo · 09:45 · Câmera 2 e Som'."""
    evento = vagas[0].evento
    dia = _dia(evento.data_inicio)
    quantas = '1 vaga aberta' if len(vagas) == 1 else f'{len(vagas)} vagas abertas'
    funcoes = list(dict.fromkeys(v.funcao.nome for v in vagas))
    nomes = funcoes[0] if len(funcoes) == 1 else f"{', '.join(funcoes[:-1])} e {funcoes[-1]}"
    quando = dia if dia in ('hoje', 'amanhã') else f'no {dia}'
    return (f'{quantas} {quando}',
            f'{evento.nome} · {_hora(evento.data_inicio)} · {nomes}{_quantas_querem(pessoas_que_ofereceram)}')


def lider_vagas_em_cultos(vagas, pessoas_que_ofereceram=0):
    """Vagas abertas em vários cultos, num push só: 'Vagas abertas em 3 cultos' · '5 vagas · amanhã, dom 20/12 e …'."""
    datas = sorted({v.evento_id: v.evento.data_inicio for v in vagas}.values())
    dias = list(dict.fromkeys(_dia(d) for d in datas))
    quando = dias[0] if len(dias) == 1 else f"{', '.join(dias[:-1])} e {dias[-1]}"
    return (f'Vagas abertas em {len(datas)} cultos',
            f'{len(vagas)} vagas · {quando}{_quantas_querem(pessoas_que_ofereceram)}')


def lider_vagas_de_quem_saiu(nome, escalas):
    """Voluntário excluiu a conta: as escalas futuras dele, de uma equipe, viraram vaga."""
    if len(escalas) == 1:
        escala = escalas[0]
        return 'Vaga aberta na escala', f'{nome} saiu do Connect · {_quando(escala.evento.data_inicio)} · {escala.funcao.nome}'
    return 'Vagas abertas na escala', f'{nome} saiu do Connect · {len(escalas)} escalas ficaram em aberto'


# ── Chat do culto ──

def chat_do_culto(evento, equipe, novas):
    """Mensagens novas numa conversa do culto, num push só (`novas` em ordem, a última por último).

    'Chat do culto · Culto de Domingo, amanhã' · 'Ana: chego 18h' ou '3 mensagens novas · Ana: chego 18h'.
    """
    onde = f'Chat da {nome_da_equipe(equipe.nome)}' if equipe else 'Chat do culto'
    ultima = novas[-1]
    trecho = ' '.join(ultima.texto.split())
    trecho = trecho if len(trecho) <= 120 else f'{trecho[:117]}…'
    corpo = f'{_nome(ultima.autor)}: {trecho}'
    if len(novas) > 1:
        corpo = f'{len(novas)} mensagens novas · {corpo}'
    return f'{onde} · {evento.nome}, {_dia(evento.data_inicio)}', corpo


def _no_chat(mensagem):
    """'Chat do culto · Culto de Domingo, amanhã: @João leva o cabo?' (corpo dos avisos diretos do chat)."""
    evento, equipe = mensagem.evento, mensagem.equipe
    onde = f'Chat da {nome_da_equipe(equipe.nome)}' if equipe else 'Chat do culto'
    trecho = ' '.join(mensagem.texto.split())
    trecho = trecho if len(trecho) <= 120 else f'{trecho[:117]}…'
    return f'{onde} · {evento.nome}, {_dia(evento.data_inicio)}: {trecho}'


def mencao_no_chat(mensagem):
    """Marcado com @: 'Ana mencionou você' · 'Chat do culto · Culto de Domingo, amanhã: @João leva o cabo?'."""
    return f'{_nome(mensagem.autor)} mencionou você', _no_chat(mensagem)


def resposta_no_chat(mensagem):
    """Responderam uma mensagem sua: 'Ana respondeu você' · 'Chat do culto · Culto de Domingo, amanhã: Levo sim'."""
    return f'{_nome(mensagem.autor)} respondeu você', _no_chat(mensagem)
