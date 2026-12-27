"""Chat do culto: uma conversa do culto inteiro e uma por equipe, para quem serve no culto.

Participam da conversa do culto todos os escalados do evento e os líderes das equipes que servem nele;
da conversa de uma equipe, os escalados dela e os líderes dela. O admin abre e apaga em qualquer uma,
mas só é avisado onde participa. Todos escrevem até o evento terminar; depois a conversa fica só para
leitura e é apagada DIAS_DEPOIS dias após o fim (tarefa diária). O admin pode bloquear o chat do culto
(todas as conversas dele ficam só para leitura) e desbloquear depois.

Aviso de mensagem nova: um push agrupado por conversa, no máximo um a cada INTERVALO_DO_AVISO minutos
por pessoa, nunca da própria mensagem nem para quem silenciou a conversa. Quem é marcado com @ ou tem
a mensagem respondida recebe o aviso na hora, mesmo com a conversa silenciada, e aquela mensagem não
entra no aviso agrupado dessa pessoa.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from equipe.models import Equipe, Lideranca
from escalaconnect import mensagens_push, monitor_fila
from escalaconnect.push import notificar_push
from escalaconnect.regras import RegraDeNegocio
from evento.models import Evento, Notification

from .models import Escala, LeituraDoChat, MensagemDoCulto

logger = logging.getLogger(__name__)

DIAS_DEPOIS = getattr(settings, 'CHAT_DIAS_DEPOIS', 7)
# Minutos entre dois avisos da mesma conversa para a mesma pessoa.
INTERVALO_DO_AVISO = getattr(settings, 'CHAT_INTERVALO_DO_AVISO', 15)
# Segundos de espera antes do aviso: junta num push as mensagens escritas em sequência.
ESPERA_DO_AVISO = getattr(settings, 'CHAT_ESPERA_DO_AVISO', 30)
TAMANHO_MAXIMO = 1000
LIMITE = 200  # mensagens mais recentes devolvidas por conversa


def _admin(usuario):
    return usuario.is_staff or usuario.is_superuser


def aberta(evento):
    return evento.data_fim > timezone.now()


def apaga_em(evento):
    return evento.data_fim + timedelta(days=DIAS_DEPOIS)


def equipes_do_evento(evento):
    """Equipes com alguma função (vaga ou escalado) no evento."""
    return Equipe.objects.filter(funcao__escala__evento=evento).distinct()


def minhas_equipes(usuario, evento):
    """Equipes do evento em que a pessoa está escalada ou que ela lidera, por nome."""
    ids = set(
        Escala.objects.filter(evento=evento, usuario=usuario).values_list('funcao__equipe_id', flat=True)
    ) | set(
        Lideranca.objects.filter(usuario=usuario, equipe__in=equipes_do_evento(evento)).values_list('equipe_id', flat=True)
    )
    return Equipe.objects.filter(pk__in=ids).order_by('nome')


def conversas(usuario, evento):
    """[None (o culto inteiro), equipe, ...] que aparecem para a pessoa.

    Vazio: ela não participa ou a conversa já foi apagada (DIAS_DEPOIS dias depois do culto).
    """
    if timezone.now() >= apaga_em(evento):
        return []
    equipes = list(minhas_equipes(usuario, evento))
    if not equipes and not _admin(usuario):
        return []
    return [None, *equipes]


def pode_ver(usuario, evento, equipe):
    if _admin(usuario):
        return equipe is None or equipes_do_evento(evento).filter(pk=equipe.pk).exists()
    minhas = minhas_equipes(usuario, evento)
    return minhas.exists() if equipe is None else minhas.filter(pk=equipe.pk).exists()


def moderador(usuario, evento, equipe):
    """Admin ou líder da equipe (na conversa do culto, de qualquer equipe do culto) apaga mensagens dos outros."""
    if _admin(usuario):
        return True
    equipes = [equipe] if equipe else equipes_do_evento(evento)
    return Lideranca.objects.filter(usuario=usuario, equipe__in=equipes).exists()


def participantes(evento, equipe):
    """Quem é avisado: escalados e líderes (da equipe, ou de todas as equipes do culto)."""
    escalas = Escala.objects.filter(evento=evento, usuario__isnull=False, usuario__is_active=True)
    lideres = Lideranca.objects.filter(usuario__is_active=True)
    if equipe:
        escalas, lideres = escalas.filter(funcao__equipe=equipe), lideres.filter(equipe=equipe)
    else:
        lideres = lideres.filter(equipe__in=equipes_do_evento(evento))
    return set(escalas.values_list('usuario_id', flat=True)) | set(lideres.values_list('usuario_id', flat=True))


def mensagens(evento, equipe):
    return (MensagemDoCulto.objects.filter(evento=evento, equipe=equipe)
            .select_related('autor', 'resposta_a__autor').prefetch_related('mencionados'))


def pessoas_para_mencionar(usuario, evento, equipe):
    """Quem dá para marcar com @ na conversa (os participantes, menos a própria pessoa), por nome."""
    ids = participantes(evento, equipe) - {usuario.pk}
    rotulo = rotulos(evento, equipe, ids)
    pessoas = [{'id': u.pk, 'nome': u.get_full_name() or u.username, 'rotulo': rotulo.get(u.pk, '')}
               for u in get_user_model().objects.filter(pk__in=ids)]
    return sorted(pessoas, key=lambda p: p['nome'].lower())


def _leitura(usuario_id, evento, equipe):
    try:
        return LeituraDoChat.objects.get_or_create(usuario_id=usuario_id, evento=evento, equipe=equipe)[0]
    except IntegrityError:  # criada ao mesmo tempo por outra requisição
        return LeituraDoChat.objects.get(usuario_id=usuario_id, evento=evento, equipe=equipe)


def nao_lidas(usuario, evento, equipe):
    leitura = LeituraDoChat.objects.filter(usuario=usuario, evento=evento, equipe=equipe).first()
    return (mensagens(evento, equipe).filter(pk__gt=leitura.ultima_lida if leitura else 0)
            .exclude(autor=usuario).count())


def resumo(usuario, evento, equipe):
    """Uma conversa na lista do culto: título, não lidas e se está silenciada."""
    leitura = LeituraDoChat.objects.filter(usuario=usuario, evento=evento, equipe=equipe).first()
    return {
        'equipe': {'id': equipe.pk, 'nome': equipe.nome} if equipe else None,
        'titulo': equipe.nome if equipe else 'Culto',
        'nao_lidas': nao_lidas(usuario, evento, equipe),
        'silenciada': bool(leitura and leitura.silenciada),
    }


def ler(usuario, evento, equipe):
    """As mensagens mais recentes da conversa (em ordem), já marcadas como lidas."""
    lista = list(mensagens(evento, equipe).order_by('-pk')[:LIMITE])[::-1]
    if lista:
        leitura = _leitura(usuario.pk, evento, equipe)
        if leitura.ultima_lida < lista[-1].pk:
            LeituraDoChat.objects.filter(pk=leitura.pk).update(ultima_lida=lista[-1].pk)
    return lista


def rotulos(evento, equipe, autor_ids):
    """O que aparece ao lado do nome: a equipe (conversa do culto) ou a função (conversa da equipe).

    Líder que não está escalado aparece como 'Líder · Som' (culto) ou 'Líder' (equipe).
    """
    escalas = (Escala.objects.filter(evento=evento, usuario_id__in=autor_ids)
               .select_related('funcao__equipe').order_by('funcao__equipe__nome', 'funcao__nome'))
    if equipe:
        escalas = escalas.filter(funcao__equipe=equipe)
    nomes = {}
    for escala in escalas:
        nome = escala.funcao.nome if equipe else escala.funcao.equipe.nome
        if nome not in nomes.setdefault(escala.usuario_id, []):
            nomes[escala.usuario_id].append(nome)
    lideres = (Lideranca.objects.filter(usuario_id__in=set(autor_ids) - set(nomes))
               .filter(equipe__in=[equipe] if equipe else equipes_do_evento(evento))
               .select_related('equipe').order_by('equipe__nome'))
    for lideranca in lideres:
        if equipe:
            nomes[lideranca.usuario_id] = ['Líder']
        else:
            nomes.setdefault(lideranca.usuario_id, ['Líder']).append(lideranca.equipe.nome)
    return {usuario_id: ' · '.join(partes) for usuario_id, partes in nomes.items()}


def enviar(usuario, evento, equipe, texto, mencoes=(), resposta_a=None):
    texto = (texto or '').strip()
    if not texto:
        raise RegraDeNegocio('Escreva a mensagem.', code='mensagem_vazia')
    if len(texto) > TAMANHO_MAXIMO:
        raise RegraDeNegocio(f'A mensagem passa de {TAMANHO_MAXIMO} letras.', code='mensagem_longa')
    if not aberta(evento):
        raise RegraDeNegocio('O culto já terminou: a conversa ficou só para leitura.', code='chat_fechado')
    if evento.chat_bloqueado:
        raise RegraDeNegocio('O chat deste culto foi bloqueado pela administração.', code='chat_bloqueado')
    mencoes = set(mencoes) - {usuario.pk}
    if mencoes - participantes(evento, equipe):
        raise RegraDeNegocio('Só dá para marcar quem participa desta conversa.', code='mencao_invalida')
    if resposta_a is not None:
        resposta_a = mensagens(evento, equipe).filter(pk=resposta_a).first()
        if resposta_a is None:
            raise RegraDeNegocio('A mensagem respondida não está mais nesta conversa.', code='resposta_invalida')
    mensagem = MensagemDoCulto.objects.create(evento=evento, equipe=equipe, autor=usuario, texto=texto,
                                              resposta_a=resposta_a)
    if mencoes:
        mensagem.mencionados.set(mencoes)
    LeituraDoChat.objects.filter(pk=_leitura(usuario.pk, evento, equipe).pk).update(ultima_lida=mensagem.pk)
    evento_id, equipe_id, mensagem_id = evento.pk, equipe.pk if equipe else None, mensagem.pk
    transaction.on_commit(lambda: agendar_aviso(evento_id, equipe_id))
    if mencoes or (resposta_a and resposta_a.autor_id != usuario.pk):
        transaction.on_commit(lambda: agendar_aviso_direto(mensagem_id))
    return mensagem


def pode_bloquear(usuario):
    return _admin(usuario)


def bloquear(usuario, evento, bloqueado):
    """Só o admin bloqueia (ou desbloqueia) o chat do culto inteiro."""
    if not pode_bloquear(usuario):
        raise RegraDeNegocio('Só a administração bloqueia o chat do culto.', code='sem_permissao')
    Evento.objects.filter(pk=evento.pk).update(chat_bloqueado=bloqueado)
    evento.chat_bloqueado = bloqueado


def apagar(usuario, mensagem):
    if mensagem.autor_id != usuario.pk and not moderador(usuario, mensagem.evento, mensagem.equipe):
        raise RegraDeNegocio('Só quem escreveu ou um líder pode apagar a mensagem.', code='sem_permissao')
    mensagem.delete()


def silenciar(usuario, evento, equipe, silenciada=True):
    LeituraDoChat.objects.filter(pk=_leitura(usuario.pk, evento, equipe).pk).update(silenciada=silenciada)


def agendar_aviso(evento_id, equipe_id, quando=None):
    from api.tasks import avisar_chat_task

    try:
        if quando:
            avisar_chat_task.apply_async(args=[evento_id, equipe_id], eta=quando)
        else:
            avisar_chat_task.apply_async(args=[evento_id, equipe_id], countdown=ESPERA_DO_AVISO)
    except Exception as erro:
        # Fila fora do ar: a mensagem já está salva; só o aviso se perde.
        logger.exception('Aviso do chat não enfileirado: evento %s, equipe %s', evento_id, equipe_id)
        monitor_fila.falhou_ao_enfileirar('Aviso do chat', erro)
    else:
        monitor_fila.enfileirou()


def agendar_aviso_direto(mensagem_id):
    from api.tasks import avisar_direto_no_chat_task

    try:
        avisar_direto_no_chat_task.delay(mensagem_id)
    except Exception as erro:
        logger.exception('Aviso direto do chat não enfileirado: mensagem %s', mensagem_id)
        monitor_fila.falhou_ao_enfileirar('Aviso direto do chat', erro)
    else:
        monitor_fila.enfileirou()


def avisar_direto(mensagem_id):
    """Push na hora para os marcados com @ e para quem teve a mensagem respondida, mesmo com a
    conversa silenciada. Quem foi marcado e respondido ao mesmo tempo recebe um aviso só (o de menção)."""
    mensagem = (MensagemDoCulto.objects.select_related('evento', 'equipe', 'autor', 'resposta_a')
                .prefetch_related('mencionados').filter(pk=mensagem_id).first())
    if not mensagem:
        return 0  # apagada antes do aviso
    dados = {'evento_id': mensagem.evento_id, 'equipe_id': mensagem.equipe_id}
    avisados = set()
    for usuario in mensagem.mencionados.all():
        notificar_push(usuario.pk, *mensagens_push.mencao_no_chat(mensagem), tipo='chat',
                       purpose=Notification.PURPOSE_CHAT_MENTION, guardar_aviso=False, dados=dados)
        avisados.add(usuario.pk)
    respondido = mensagem.resposta_a.autor_id if mensagem.resposta_a else None
    if respondido and respondido != mensagem.autor_id and respondido not in avisados:
        notificar_push(respondido, *mensagens_push.resposta_no_chat(mensagem), tipo='chat',
                       purpose=Notification.PURPOSE_CHAT_REPLY, guardar_aviso=False, dados=dados)
        avisados.add(respondido)
    return len(avisados)


def avisar_mensagens_novas(evento_id, equipe_id):
    """Um push por pessoa com as mensagens que ela ainda não leu nem recebeu em aviso.

    Quem foi avisado há menos de INTERVALO_DO_AVISO minutos espera: a tarefa se reagenda para quando
    o primeiro intervalo acabar. Pode rodar repetida: a linha de leitura é travada e só avisa o que
    é novo. Devolve quantos avisos enviou.
    """
    evento = Evento.objects.filter(pk=evento_id).first()
    equipe = Equipe.objects.filter(pk=equipe_id).first() if equipe_id else None
    if not evento or (equipe_id and not equipe):
        return 0
    todas = mensagens(evento, equipe)
    ultima = todas.last()
    if not ultima:
        return 0
    agora, intervalo = timezone.now(), timedelta(minutes=INTERVALO_DO_AVISO)
    enviados, proxima = 0, None
    for usuario_id in participantes(evento, equipe):
        with transaction.atomic():
            leitura = LeituraDoChat.objects.select_for_update().get(pk=_leitura(usuario_id, evento, equipe).pk)
            if leitura.silenciada:
                continue
            # As que marcaram ou responderam a pessoa já foram avisadas na hora (avisar_direto).
            novas = list(todas.filter(pk__gt=max(leitura.ultima_lida, leitura.avisada_ate))
                         .exclude(autor_id=usuario_id).exclude(mencionados__id=usuario_id)
                         .exclude(resposta_a__autor_id=usuario_id))
            if not novas:
                continue
            if leitura.avisada_em and agora - leitura.avisada_em < intervalo:
                liberada = leitura.avisada_em + intervalo
                proxima = min(proxima or liberada, liberada)
                continue
            notificar_push(
                usuario_id, *mensagens_push.chat_do_culto(evento, equipe, novas),
                tipo='chat', purpose=Notification.PURPOSE_CHAT, guardar_aviso=False,
                dados={'evento_id': evento.pk, 'equipe_id': equipe.pk if equipe else None},
            )
            leitura.avisada_ate, leitura.avisada_em = ultima.pk, agora
            leitura.save(update_fields=['avisada_ate', 'avisada_em'])
            enviados += 1
    # Com a fila "na hora" (testes, desenvolvimento) o reagendamento rodaria em seguida, sem fim.
    if proxima and not settings.CELERY_TASK_ALWAYS_EAGER:
        agendar_aviso(evento_id, equipe_id, quando=proxima)
    return enviados


def apagar_conversas_antigas():
    """Apaga as conversas dos cultos que terminaram há mais de DIAS_DEPOIS dias."""
    limite = timezone.now() - timedelta(days=DIAS_DEPOIS)
    apagadas, _ = MensagemDoCulto.objects.filter(evento__data_fim__lt=limite).delete()
    LeituraDoChat.objects.filter(evento__data_fim__lt=limite).delete()
    return apagadas
