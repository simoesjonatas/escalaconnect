"""Comunicados no site: os recebidos (todos), escrever e ver os enviados (líder e admin).

As regras são as mesmas do app (api/comunicados.py): o líder manda para as equipes que lidera e o
admin para todos ou só para os líderes; quem tem o app recebe push, os outros recebem e-mail.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from api import comunicados
from api.models import Comunicado, DestinatarioDoComunicado
from equipe.decorators import require_lider_ou_staff
from equipe.services import equipes_lideradas
from escalaconnect.regras import RegraDeNegocio


def _pode_escrever(usuario):
    return usuario.is_staff or usuario.is_superuser or equipes_lideradas(usuario).exists()


def _numeros(comunicado):
    """'3 de 5 abriram · 1 por e-mail' (quem recebeu por e-mail não entra no "de")."""
    pessoas, lidos, por_email = comunicado.pessoas, comunicado.lidos, comunicado.por_email
    no_app = pessoas - por_email
    partes = []
    if no_app > 0:
        partes.append(f'{lidos} de {no_app} {"abriu" if lidos == 1 else "abriram"}')
    if por_email:
        partes.append(f'{por_email} por e-mail')
    return ' · '.join(partes)


def _com_numeros(qs):
    return qs.annotate(
        pessoas=Count('destinatarios'),
        lidos=Count('destinatarios', filter=Q(destinatarios__lido_em__isnull=False,
                                              destinatarios__por_email=False)),
        por_email=Count('destinatarios', filter=Q(destinatarios__por_email=True)),
    )


@login_required
def comunicados_view(request):
    recebidos = list(DestinatarioDoComunicado.objects.filter(usuario=request.user)
                     .select_related('comunicado__autor', 'comunicado__equipe')
                     .order_by('-comunicado__criado_em')[:50])
    for destinatario in recebidos:
        destinatario.remetente = comunicados.remetente(destinatario.comunicado)
    pode_escrever = _pode_escrever(request.user)
    enviados = []
    if pode_escrever or Comunicado.objects.filter(autor=request.user).exists():
        enviados = list(_com_numeros(Comunicado.objects.filter(autor=request.user).select_related('equipe'))
                        .order_by('-criado_em')[:50])
        for comunicado in enviados:
            comunicado.para_quem = comunicados.para_quem(comunicado)
            comunicado.numeros = _numeros(comunicado)
    return render(request, 'comunicados/lista.html', {
        'recebidos': recebidos, 'enviados': enviados, 'pode_escrever': pode_escrever})


@require_lider_ou_staff
def comunicado_novo(request):
    destinos = comunicados.destinos(request.user)
    for destino in destinos:
        destino['valor'] = f"{destino['para']}:{destino['equipe_id'] or ''}"
    if not destinos:
        messages.error(request, 'Você não lidera nenhuma equipe para mandar comunicados.')
        return redirect('comunicados')
    dados = {'destino': destinos[0]['valor'], 'titulo': '', 'texto': ''}
    if request.method == 'POST':
        dados = {campo: request.POST.get(campo, '').strip() for campo in ('destino', 'titulo', 'texto')}
        para, _, equipe_id = dados['destino'].partition(':')
        try:
            if len(dados['titulo']) > 120:
                raise RegraDeNegocio('O título passa de 120 caracteres.', code='longo')
            comunicado = comunicados.enviar(request.user, para, dados['titulo'], dados['texto'],
                                            int(equipe_id) if equipe_id.isdigit() else None)
        except RegraDeNegocio as erro:
            messages.error(request, str(erro))
        else:
            messages.success(request, f'Comunicado enviado para {comunicados.para_quem(comunicado)}.')
            return redirect('comunicado_detalhe', pk=comunicado.pk)
    return render(request, 'comunicados/novo.html', {
        'destinos': destinos, 'dados': dados, 'tamanho_maximo': Comunicado.TAMANHO_MAXIMO})


@login_required
def comunicado_detalhe(request, pk):
    comunicado = get_object_or_404(
        comunicados.visivel_para(request.user).select_related('autor', 'equipe'), pk=pk)
    meu = comunicado.autor_id == request.user.pk
    numeros = ''
    if meu:
        numeros = _numeros(_com_numeros(Comunicado.objects.filter(pk=comunicado.pk)).get())
    else:
        comunicados.marcar_lido(comunicado, request.user)
    return render(request, 'comunicados/detalhe.html', {
        'comunicado': comunicado,
        'remetente': comunicados.remetente(comunicado),
        'para_quem': comunicados.para_quem(comunicado),
        'meu': meu,
        'numeros': numeros,
    })
