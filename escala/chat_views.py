"""Chat do culto no site: as mesmas conversas do app, com as regras de escala/chat.py.

A página traz a conversa escolhida (`?equipe=<id>`; sem equipe = o culto inteiro). O JavaScript da
página busca as mensagens novas de tempos em tempos e envia/apaga sem recarregar; sem JavaScript,
os formulários funcionam com POST normal e voltam para a página.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from api.views.chat import _mensagem
from equipe.models import Equipe
from escalaconnect.regras import RegraDeNegocio
from evento.models import Evento

from . import chat
from .models import MensagemDoCulto


def entrada_do_chat(usuario, evento):
    """Para o botão "Chat do culto": título, não lidas e link; None se a pessoa não participa."""
    conversas = chat.conversas(usuario, evento)
    if not conversas:
        return None
    if evento.chat_bloqueado:
        titulo = 'Chat do culto (bloqueado)'
    elif chat.aberta(evento):
        titulo = 'Chat do culto'
    else:
        titulo = 'Chat do culto (só leitura)'
    return {
        'titulo': titulo,
        'nao_lidas': sum(chat.nao_lidas(usuario, evento, equipe) for equipe in conversas),
        'url': reverse('chat_do_culto', args=[evento.pk]),
    }


def _equipe(usuario, evento, equipe_id):
    """A equipe da conversa (None = culto inteiro); 404 para quem não participa dela."""
    equipe = None
    if equipe_id not in (None, ''):
        try:
            equipe = Equipe.objects.filter(pk=int(equipe_id)).first()
        except (TypeError, ValueError):
            equipe = None
        if equipe is None:
            raise Http404('Conversa não encontrada.')
    if not chat.pode_ver(usuario, evento, equipe):
        raise Http404('Conversa não encontrada.')
    return equipe


def _url(evento, equipe):
    url = reverse('chat_do_culto', args=[evento.pk])
    return f'{url}?equipe={equipe.pk}' if equipe else url


def _por_script(request):
    return request.headers.get('X-Requested-With') == 'fetch'


def _contexto_das_mensagens(usuario, evento, equipe):
    """As mensagens (já marcadas como lidas) no formato do app, para o template."""
    lista = chat.ler(usuario, evento, equipe)
    rotulos = chat.rotulos(evento, equipe, {m.autor_id for m in lista})
    pode_moderar = chat.moderador(usuario, evento, equipe)
    return {
        'mensagens': [_mensagem(m, usuario, rotulos, pode_moderar) for m in lista],
        'pode_escrever': chat.aberta(evento) and not evento.chat_bloqueado,
        'evento': evento,
        'equipe': equipe,
    }


def _parcial(request, evento, equipe, status=200):
    return render(request, 'escala/_mensagens_do_chat.html',
                  _contexto_das_mensagens(request.user, evento, equipe), status=status)


@login_required
def chat_do_culto(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    conversas = chat.conversas(request.user, evento)
    if not conversas:
        messages.info(request, 'O chat é de quem serve neste culto (e já foi apagado se o culto terminou há '
                               f'mais de {chat.DIAS_DEPOIS} dias).')
        return redirect('minhas_escalas')
    equipe = _equipe(request.user, evento, request.GET.get('equipe'))
    contexto = _contexto_das_mensagens(request.user, evento, equipe)
    # Depois de ler, para a conversa aberta já vir sem não lidas.
    abas = []
    for conversa in conversas:
        resumo = chat.resumo(request.user, evento, conversa)
        resumo['url'] = _url(evento, conversa)
        resumo['ativa'] = conversa == equipe
        abas.append(resumo)
    contexto.update({
        'abas': abas,
        'aberta': chat.aberta(evento),
        'bloqueado': evento.chat_bloqueado,
        'pode_bloquear': chat.pode_bloquear(request.user),
        'silenciada': next(a['silenciada'] for a in abas if a['ativa']),
        'apaga_em': chat.apaga_em(evento),
        'pessoas': chat.pessoas_para_mencionar(request.user, evento, equipe),
        'tamanho_maximo': chat.TAMANHO_MAXIMO,
        'url_da_conversa': _url(evento, equipe),
    })
    return render(request, 'escala/chat_do_culto.html', contexto)


@login_required
def mensagens_do_chat(request, pk):
    """Só a lista de mensagens (o script da página busca de tempos em tempos)."""
    evento = get_object_or_404(Evento, pk=pk)
    return _parcial(request, evento, _equipe(request.user, evento, request.GET.get('equipe')))


@login_required
@require_POST
def enviar_no_chat(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    equipe = _equipe(request.user, evento, request.POST.get('equipe'))
    try:
        mencoes = {int(i) for i in request.POST.getlist('mencoes') if i.isdigit()}
        resposta_a = request.POST.get('resposta_a')
        resposta_a = int(resposta_a) if resposta_a and resposta_a.isdigit() else None
        chat.enviar(request.user, evento, equipe, request.POST.get('texto', '')[:chat.TAMANHO_MAXIMO * 2],
                    mencoes, resposta_a)
    except RegraDeNegocio as erro:
        if _por_script(request):
            return HttpResponseBadRequest(str(erro), content_type='text/plain; charset=utf-8')
        messages.error(request, str(erro))
        return redirect(_url(evento, equipe))
    if _por_script(request):
        return _parcial(request, evento, equipe)
    return redirect(_url(evento, equipe))


@login_required
@require_POST
def apagar_do_chat(request, pk):
    mensagem = get_object_or_404(MensagemDoCulto.objects.select_related('evento', 'equipe'), pk=pk)
    evento, equipe = mensagem.evento, mensagem.equipe
    if not chat.pode_ver(request.user, evento, equipe):
        raise Http404('Mensagem não encontrada.')
    try:
        chat.apagar(request.user, mensagem)
    except RegraDeNegocio as erro:
        if _por_script(request):
            return HttpResponse(str(erro), status=403, content_type='text/plain; charset=utf-8')
        messages.error(request, str(erro))
        return redirect(_url(evento, equipe))
    if _por_script(request):
        return _parcial(request, evento, equipe)
    return redirect(_url(evento, equipe))


@login_required
@require_POST
def silenciar_chat(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    equipe = _equipe(request.user, evento, request.POST.get('equipe'))
    silenciada = request.POST.get('silenciada') == '1'
    chat.silenciar(request.user, evento, equipe, silenciada)
    messages.success(request, 'Conversa silenciada: você não recebe avisos dela no app (só quando te marcarem '
                              'ou responderem).' if silenciada else 'Avisos da conversa ligados de novo.')
    return redirect(_url(evento, equipe))


@login_required
@require_POST
def bloquear_chat(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    equipe = _equipe(request.user, evento, request.POST.get('equipe'))
    bloqueado = request.POST.get('bloqueado') == '1'
    try:
        chat.bloquear(request.user, evento, bloqueado)
    except RegraDeNegocio as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, 'Chat do culto bloqueado: ninguém escreve até você desbloquear.' if bloqueado
                         else 'Chat do culto desbloqueado.')
    return redirect(_url(evento, equipe))
