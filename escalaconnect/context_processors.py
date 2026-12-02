def novidades(request):
    """Quantas novidades a pessoa ainda não viu (bolinha no item "Novidades" do menu)."""
    if not getattr(request, 'user', None) or not request.user.is_authenticated:
        return {}
    from api.novidades import nao_vistas

    return {'novidades_nao_vistas': nao_vistas(request.user).count()}
