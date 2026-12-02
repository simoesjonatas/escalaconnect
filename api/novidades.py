"""Novidades do app e do site: quais a pessoa vê e quais ainda não viu."""
from .models import LeituraDeNovidades, Novidade


def _lidera(usuario):
    return usuario.is_staff or usuario.is_superuser or usuario.is_leader()


def novidades_para(usuario):
    """Publicadas, da mais nova para a mais antiga; as "só líderes" só para quem lidera."""
    qs = Novidade.objects.filter(publicada=True)
    if not _lidera(usuario):
        qs = qs.filter(publico=Novidade.PUBLICO_TODOS)
    return qs


def ultima_vista(usuario):
    return LeituraDeNovidades.objects.filter(usuario=usuario).values_list('ultima_vista', flat=True).first() or 0


def nao_vistas(usuario):
    return novidades_para(usuario).filter(pk__gt=ultima_vista(usuario))


def marcar_vistas(usuario):
    """Tudo o que existe hoje passa a contar como visto."""
    maior = novidades_para(usuario).order_by('-pk').values_list('pk', flat=True).first() or 0
    LeituraDeNovidades.objects.update_or_create(usuario=usuario, defaults={'ultima_vista': maior})
    return maior
