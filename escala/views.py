from escala.chat_views import entrada_do_chat
from django.shortcuts import render, get_object_or_404, redirect
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.urls import reverse
from django.http import HttpResponseNotFound, JsonResponse, HttpResponse
from escala import agenda
from escala.models import Escala, Funcao
from evento.models import Evento
from evento.services import aplicar_funcoes
from escala.forms import EscalaForm, MultiEscalaForm, AplicarFuncoesEventosForm
from escala.solicitacao_desistencia_forms import DesistenciaForm
from equipe.decorators import require_lideranca 
from django.contrib.auth.decorators import login_required
from django.utils.timezone import now, localtime
from django.contrib import messages
from django.conf import settings
from usuario.models import Usuario
from equipe.models import Lideranca, Equipe
from escala.utils import (
    LIMITE_ESCALAS_POR_MES, anotar_podem_servir, escalas_com_situacao, ofertas_da_vaga, preencher_vagas, resumo_das_escalas,
    usuarios_disponiveis_para_evento,
)
from escala.services import (
    RegraDeNegocio, confirmar_escala, escalas_futuras, excluir_escala, tirar_da_escala, validar_confirmacao,
)


def _user_can_manage_event_functions(user):
    if not user.is_authenticated:
        return False
    if user.is_staff or user.is_superuser:
        return True
    return Lideranca.objects.filter(usuario=user).exists()


def escalas_por_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)

    order_by = request.GET.get('order_by', 'id')
    direction = request.GET.get('direction', 'asc')
    query = request.GET.get('q', '')

    if direction == 'desc':
        order_by = f'-{order_by}'

    todas = Escala.objects.filter(evento=evento)
    escalas = escalas_com_situacao(
        todas.filter(
            Q(usuario__username__icontains=query) |
            Q(usuario__first_name__icontains=query) |
            Q(funcao__nome__icontains=query)
        )
    ).order_by(order_by, 'pk')

    paginator = Paginator(escalas, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # Prévia para o líder: quem pode servir em cada função ainda não fechada.
    anotar_podem_servir(page_obj)

    resumo = resumo_das_escalas(todas)

    escala_fields = [
        ('funcao__nome', 'Função'),
        ('usuario__first_name', 'Pessoa'),
        ('confirmada', 'Situação'),
    ]

    context = {
        'evento': evento,
        'page_obj': page_obj,
        'order_by': order_by.lstrip('-'),
        'direction': direction,
        'escala_fields': escala_fields,
        'resumo': resumo,
        'query': query,
        'chat': entrada_do_chat(request.user, evento),
    }
    return render(request, 'escala/escala_list.html', context)

@require_lideranca
def escala_create(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    if request.method == 'POST':
        form = EscalaForm(request.POST, evento=evento)
        if form.is_valid():
            escala = form.save(commit=False)
            escala.evento = evento
            escala.save()
            return redirect(reverse('evento_escalas', args=[pk]))
    else:
        form = EscalaForm(evento=evento)

    return render(request, 'escala/escala_form.html', {'form': form, 'evento': evento})

@require_lideranca
def escala_update(request, pk):
    escala = get_object_or_404(Escala, pk=pk)
    if request.method == 'POST':
        form = EscalaForm(request.POST, instance=escala)
        if form.is_valid():
            form.save()
            return redirect('evento_escalas', pk=escala.evento.pk)
    else:
        form = EscalaForm(instance=escala)

    return render(request, 'escala/escala_form.html', {'form': form, 'escala': escala, 'evento': escala.evento})

def _pode_mudar_a_escala(usuario, escala):
    """Admin ou líder da equipe da escala."""
    return (usuario.is_staff or usuario.is_superuser
            or Lideranca.objects.filter(usuario=usuario, equipe=escala.funcao.equipe).exists())


@login_required
def escala_delete(request, pk):
    """Exclui a função do evento; quem estava escalado recebe um aviso (escala.services)."""
    escala = get_object_or_404(Escala.objects.select_related('evento', 'funcao__equipe', 'usuario'), pk=pk)
    if not _pode_mudar_a_escala(request.user, escala):
        return render(request, '403_forbidden.html', status=403)
    if request.method == 'POST':
        evento_id = escala.evento_id
        excluir_escala(escala)
        messages.success(request, 'Função excluída do evento.')
        return redirect('evento_escalas', pk=evento_id)

    return render(request, 'escala/escala_confirm_delete.html', {'escala': escala})

# @require_lideranca
def escala_detail(request, pk):
    escala = get_object_or_404(Escala, pk=pk)
    evento = escala.evento
    is_leader = Lideranca.objects.filter(usuario=request.user, equipe=escala.funcao.equipe).exists()

    # Parâmetros de busca e ordenação
    order_by = request.GET.get('order_by', 'username')
    direction = request.GET.get('direction', 'asc')
    query = request.GET.get('q', '')

    if direction == 'desc':
        order_by = f'-{order_by}'

    # Usuários disponíveis para o evento: membros aprovados, sem conflito de horário,
    # disponíveis no intervalo e ainda não escalados. Lógica única em escala/utils
    # (elimina o N+1 que existia aqui ao consultar Ocupado/Disponível por membro).
    ids_disponiveis = usuarios_disponiveis_para_evento(
        equipe=escala.funcao.equipe,
        evento=evento,
        excluir_escala_id=escala.pk,
    )
    # Quem pode servir: quem se ofereceu (no topo da aba, mesmo sem disponibilidade) e os
    # disponíveis, sem repetir quem já está entre os que se ofereceram.
    ofertas = ofertas_da_vaga(escala, ids_disponiveis)
    ids_que_ofereceram = {o.candidato_id for o in ofertas}
    usuarios_disponiveis = list(Usuario.objects.filter(id__in=ids_disponiveis).exclude(id__in=ids_que_ofereceram))

    # Aplica o filtro de busca
    if query:
        usuarios_disponiveis = [
            usuario for usuario in usuarios_disponiveis
            if query.lower() in usuario.username.lower() or
               query.lower() in usuario.first_name.lower() or
               query.lower() in usuario.last_name.lower() or
               query.lower() in usuario.email.lower()
        ]

    # Ordena os usuários
    field = order_by.lstrip('-')
    reverse = order_by.startswith('-')
    usuarios_disponiveis = sorted(
        usuarios_disponiveis,
        key=lambda u: getattr(u, field, '').lower() if isinstance(getattr(u, field, ''), str) else getattr(u, field, ''),
        reverse=reverse
    )

    # Paginação
    paginator = Paginator(usuarios_disponiveis, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # Quantas vezes cada disponível (na página atual) já foi escalado neste mês
    # nesta equipe — ajuda o líder a equilibrar quem já serviu bastante. Usa o mês
    # no fuso local (mesma contagem do auto-escalar).
    mes_evento = localtime(evento.data_inicio)
    ids_pagina = [u.id for u in page_obj.object_list]
    servicos_no_mes = dict(
        Escala.objects
        .filter(
            funcao__equipe=escala.funcao.equipe,
            usuario_id__in=ids_pagina,
            evento__data_inicio__year=mes_evento.year,
            evento__data_inicio__month=mes_evento.month,
        )
        .values('usuario_id')
        .annotate(total=Count('id'))
        .values_list('usuario_id', 'total')
    )
    for u in page_obj.object_list:
        u.servicos_no_mes = servicos_no_mes.get(u.id, 0)

    usuario_fields = [
        ('username', 'Nome de Usuário'),
        ('first_name', 'Nome'),
        ('last_name', 'Sobrenome'),
        ('email', 'Email'),
    ]

    return render(request, 'escala/escala_detail.html', {
        'escala': escala,
        'usuarios_disponiveis': page_obj,
        # Quem se ofereceu aparece no topo da primeira página, quando não há busca.
        'ofertas': ofertas if not query and page_obj.number == 1 else [],
        'podem_servir_total': len(ofertas) + paginator.count,
        'is_leader': is_leader,
        'page_obj': page_obj,
        'order_by': order_by.lstrip('-'),
        'direction': direction,
        'usuario_fields': usuario_fields,
        'query': query,
        'limite_escalas_mes': getattr(settings, 'ESCALA_LIMITE_POR_MES', LIMITE_ESCALAS_POR_MES),
    })


@login_required
def minhas_escalas(request):
    # Cards ordenados pela data do evento (a próxima escala primeiro).
    order_by = request.GET.get('order_by', 'evento__data_inicio')
    direction = request.GET.get('direction', 'asc')
    query = request.GET.get('q', '')

    if direction == 'desc':
        order_by = f'-{order_by}'

    # Apenas escalas do usuário autenticado em eventos de hoje em diante.
    escalas = escalas_futuras(request.user).filter(
        Q(evento__nome__icontains=query) |
        Q(funcao__equipe__nome__icontains=query) |
        Q(funcao__nome__icontains=query)
    ).order_by(order_by)

    paginator = Paginator(escalas, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    escala_fields = [
        ('evento__nome', 'Evento'),
        ('funcao__equipe__nome', 'Equipe'),
        ('funcao__nome', 'Função'),
        ('confirmada', 'Confirmada'),
        ('data_confirmacao', 'Data de Confirmação'),
    ]

    context = {
        'page_obj': page_obj,
        'order_by': order_by.lstrip('-'),
        'direction': direction,
        'escala_fields': escala_fields,
        'query': query
    }
    return render(request, 'escala/minhas_escalas.html', context)


@login_required
def minha_escala_detail(request, pk):
    escala = get_object_or_404(Escala, pk=pk, usuario=request.user)
    if request.method == 'POST':
        form = DesistenciaForm(request.POST)
        if not form.is_valid():
            # Se o formulário não for válido, renderiza novamente com erros
            return render(request, 'escala/minha_escala_detail.html', {
                'escala': escala, 'desistencia_form': form, 'chat': entrada_do_chat(request.user, escala.evento)})
    else:
        # Se não for uma solicitação POST, simplesmente exibe a página com o formulário vazio
        form = DesistenciaForm(initial={'escala_origem': escala})
        return render(request, 'escala/minha_escala_detail.html', {
            'escala': escala, 'desistencia_form': form, 'chat': entrada_do_chat(request.user, escala.evento)})


@login_required
def escalar_usuario(request, escala_id, usuario_id):
    
    escala = get_object_or_404(Escala, pk=escala_id)
    
    # Verifica se o usuário é líder da equipe, staff ou superusuário
    is_leader = Lideranca.objects.filter(usuario=request.user, equipe=escala.funcao.equipe).exists()
    if request.user.is_staff or request.user.is_superuser or is_leader:
        if not escala.confirmada:
            usuario = get_object_or_404(Usuario, pk=usuario_id)
            escala.usuario = usuario
            escala.save()
            messages.success(request, 'Usuário escalado com sucesso!')
            return redirect('escala_detail', pk=escala_id)
        else:
            messages.error(request, 'A escala já foi confirmada e não pode ser alterada.')
    else:
        messages.error(request, 'Você não tem permissão para realizar esta ação.')
    return redirect('escala_detail', pk=escala_id)

@login_required
def escalar_usuario_equipe(request, escala_id, usuario_id):
    
    escala = get_object_or_404(Escala, pk=escala_id)
    
    # Verifica se o usuário é líder da equipe, staff ou superusuário
    is_leader = Lideranca.objects.filter(usuario=request.user, equipe=escala.funcao.equipe).exists()
    if request.user.is_staff or request.user.is_superuser or is_leader:
        if not escala.confirmada:
            usuario = get_object_or_404(Usuario, pk=usuario_id)
            escala.usuario = usuario
            escala.save()
            messages.success(request, 'Usuário escalado com sucesso!')
            return redirect(reverse('listar_escalas', kwargs={'equipe_pk': escala.equipe.pk}))
        else:
            messages.error(request, 'A escala já foi confirmada e não pode ser alterada.')
    else:
        messages.error(request, 'Você não tem permissão para realizar esta ação.')
    return redirect(reverse('listar_escalas', kwargs={'equipe_pk': escala.equipe.pk}))

def _tirar_da_escala(request, escala):
    """Tira a pessoa e deixa a vaga aberta (só por POST); ela recebe um aviso (escala.services)."""
    if request.method != 'POST':
        return
    if not _pode_mudar_a_escala(request.user, escala):
        messages.error(request, 'Você não tem permissão para mudar esta escala.')
        return
    nome = escala.usuario.get_full_name() or escala.usuario.username if escala.usuario_id else ''
    try:
        tirar_da_escala(escala)
    except RegraDeNegocio as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, f'{nome} saiu da escala e recebeu um aviso. A vaga está em aberto: '
                                  'a equipe pode se oferecer.')


@login_required
def cancelar_escala_equipe(request, escala_id):
    escala = get_object_or_404(Escala.objects.select_related('evento', 'funcao__equipe', 'usuario'), pk=escala_id)
    _tirar_da_escala(request, escala)
    return redirect('escala_detail_equipe', equipe_pk=escala.equipe.pk, pk=escala.pk)


@login_required
def cancelar_escala(request, escala_id):
    escala = get_object_or_404(Escala.objects.select_related('evento', 'funcao__equipe', 'usuario'), pk=escala_id)
    _tirar_da_escala(request, escala)
    return redirect('escala_detail', pk=escala_id)

@login_required
def confirmar_minha_escala(request, pk):
    escala = get_object_or_404(Escala, pk=pk)

    # As regras (dono, evento encerrado, já confirmada) ficam em escala/services.py,
    # compartilhadas com a API do app.
    try:
        # Confirma a escala apenas se for uma requisição POST
        if request.method == 'POST':
            confirmar_escala(escala, request.user)
            messages.success(request, "Escala confirmada com sucesso!")
        else:
            validar_confirmacao(escala, request.user)
    except RegraDeNegocio as erro:
        if erro.code == 'escala_de_outro_usuario':
            messages.error(request, str(erro))
            return redirect('minhas_escalas')
        if erro.code == 'ja_confirmada':
            messages.warning(request, str(erro))
        else:
            messages.error(request, str(erro))

    return redirect('minha_escala_detail', pk=escala.pk)


@require_lideranca
def multi_escala_create(request, evento_pk):
    evento = get_object_or_404(Evento, pk=evento_pk)

    if request.method == 'POST':
        escalas = request.POST.getlist('escalas')  # Lista de escalas enviadas pelo formulário
        for escala in escalas:
            equipe_id, funcao_id = escala.split(',')
            equipe = get_object_or_404(Equipe, pk=equipe_id)
            funcao = get_object_or_404(Funcao, pk=funcao_id)

            Escala.objects.create(
                evento=evento,
                funcao=funcao,
            )

        return redirect(reverse('evento_escalas', args=[evento.pk]))

    form = MultiEscalaForm()
    return render(request, 'escala/multi_escala_form.html', {'form': form, 'evento': evento})


def carregar_funcoes(request):
    """Retorna funções filtradas por equipe via AJAX."""
    equipe_id = request.GET.get('equipe_id')
    if equipe_id:
        funcoes = Funcao.objects.filter(equipe_id=equipe_id).values('id', 'nome')
        return JsonResponse(list(funcoes), safe=False)
    return JsonResponse([], safe=False)


@login_required
def aplicar_funcoes_eventos(request):
    if not _user_can_manage_event_functions(request.user):
        return render(request, '403_forbidden.html', status=403)

    if request.method == 'POST':
        form = AplicarFuncoesEventosForm(request.POST, user=request.user)
        if form.is_valid():
            criadas, existentes = aplicar_funcoes(form.cleaned_data['eventos'], form.funcoes_selecionadas())

            if criadas:
                messages.success(
                    request,
                    f"{criadas} função(ões) adicionada(s) aos evento(s) selecionado(s)."
                )
            if existentes:
                messages.info(
                    request,
                    f"{existentes} combinação(ões) já existiam e foram ignoradas para evitar duplicidade."
                )
            if not criadas and not existentes:
                messages.warning(request, "Selecione pelo menos um evento e uma função.")

            return redirect('aplicar_funcoes_eventos')
    else:
        form = AplicarFuncoesEventosForm(user=request.user)

    selected_equipes = {int(value) for value in request.POST.getlist('equipes') if value.isdigit()}
    selected_eventos = {int(value) for value in request.POST.getlist('eventos') if value.isdigit()}
    selected_funcoes = {int(value) for value in request.POST.getlist('funcoes') if value.isdigit()}
    selected_planejamento = request.POST.get('planejamento') or ''

    funcoes_por_equipe = {}
    for funcao in form.fields['funcoes'].queryset:
        funcoes_por_equipe.setdefault(funcao.equipe, []).append(funcao)

    context = {
        'form': form,
        'eventos': form.fields['eventos'].queryset,
        'equipes': form.fields['equipes'].queryset,
        'funcoes_por_equipe': funcoes_por_equipe,
        'selected_equipes': selected_equipes,
        'selected_eventos': selected_eventos,
        'selected_funcoes': selected_funcoes,
        'selected_planejamento': selected_planejamento,
    }
    return render(request, 'escala/aplicar_funcoes_eventos.html', context)


def _escalas_para_agenda(usuario):
    return (
        Escala.objects
        .filter(usuario=usuario)
        .select_related('evento', 'funcao', 'funcao__equipe')
        .order_by('evento__data_inicio')
    )


@login_required
def minha_agenda_ics(request):
    """Exporta as escalas do usuário como arquivo .ics (Google/Apple Calendar).

    Só eventos de hoje para frente — não faz sentido importar escalas passadas.
    """
    escalas = _escalas_para_agenda(request.user).filter(evento__data_inicio__gte=now())
    return agenda.resposta_ics(agenda.gerar_ics(escalas), 'minhas-escalas.ics')


def agenda_ics(request, token):
    """Mesmo .ics, por link assinado e sem login (botões de agenda do app).

    `?escala=ID` gera só aquela escala, para o botão "Adicionar à agenda".
    """
    # 404 direto: o handler404 do site redirecionaria para a página inicial.
    nao_encontrado = HttpResponseNotFound('Link de agenda inválido ou expirado.')
    usuario = agenda.usuario_do_token(token)
    if usuario is None:
        return nao_encontrado
    escalas = _escalas_para_agenda(usuario)
    escala_id = request.GET.get('escala')
    if escala_id:
        escalas = escalas.filter(pk=escala_id if escala_id.isdigit() else 0)
        if not escalas:
            return nao_encontrado
        return agenda.resposta_ics(agenda.gerar_ics(escalas, nome='Escala Connect'), f'escala-{escala_id}.ics')
    escalas = escalas.filter(evento__data_inicio__gte=now())
    return agenda.resposta_ics(agenda.gerar_ics(escalas), 'minhas-escalas.ics')


@login_required
def auto_escalar_evento(request, pk):
    """Preenche automaticamente as vagas vazias do evento com voluntários disponíveis.

    Distribui de forma justa, priorizando quem serviu menos nos últimos 60 dias.
    Não mexe em escalas já preenchidas nem confirma presença (isso é do voluntário).
    """
    evento = get_object_or_404(Evento, pk=pk)

    if request.method != 'POST':
        return redirect('evento_escalas', pk=pk)

    # Permissão: staff/superuser ou líder de alguma equipe envolvida no evento.
    is_admin = request.user.is_staff or request.user.is_superuser
    lidera = Lideranca.objects.filter(
        usuario=request.user, equipe__funcao__escala__evento=evento
    ).exists()
    if not (is_admin or lidera):
        return render(request, '403_forbidden.html', status=403)

    vagas = list(
        Escala.objects
        .filter(evento=evento, usuario__isnull=True)
        .select_related('funcao', 'funcao__equipe')
    )

    preenchidas = preencher_vagas(vagas)

    if not vagas:
        messages.info(request, "Não há vagas em aberto neste evento.")
    else:
        if preenchidas:
            messages.success(request, f"{preenchidas} vaga(s) preenchida(s) automaticamente.")
        restantes = len(vagas) - preenchidas
        if restantes:
            messages.warning(request, f"{restantes} vaga(s) sem voluntário disponível no momento.")

    return redirect('evento_escalas', pk=pk)
