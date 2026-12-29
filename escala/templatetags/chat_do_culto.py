"""Texto das mensagens do chat no site: quebras de linha e os "@Nome" dos marcados em destaque."""
import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag
def texto_com_mencoes(texto, mencoes):
    texto = escape(texto)
    # Nomes mais longos primeiro: "@Ana Paula" não vira "@Ana" + " Paula".
    nomes = sorted({escape(m['nome']) for m in mencoes or []}, key=len, reverse=True)
    if nomes:
        padrao = re.compile('(@(?:%s))' % '|'.join(re.escape(n) for n in nomes))
        texto = padrao.sub(r'<strong class="chat-mencao">\1</strong>', texto)
    return mark_safe(texto.replace('\n', '<br>'))
