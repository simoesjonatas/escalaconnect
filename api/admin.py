from django.contrib import admin

from .models import Novidade


@admin.register(Novidade)
class NovidadeAdmin(admin.ModelAdmin):
    list_display = ('data', 'titulo', 'publico', 'publicada')
    list_filter = ('publico', 'publicada')
    search_fields = ('titulo', 'texto')
    date_hierarchy = 'data'
