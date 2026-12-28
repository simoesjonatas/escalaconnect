import { Comunicado } from './types';

/** Para quem mandou: "12 de 18 abriram no app · 5 por e-mail" (quem recebeu por e-mail não conta no "de"). */
export function numerosDoComunicado(c: Comunicado) {
  const noApp = (c.pessoas ?? 0) - (c.por_email ?? 0);
  return [
    noApp > 0 ? `${c.lidos ?? 0} de ${noApp} ${c.lidos === 1 ? 'abriu' : 'abriram'} no app` : null,
    c.por_email ? `${c.por_email} por e-mail` : null,
  ]
    .filter(Boolean)
    .join(' · ');
}
