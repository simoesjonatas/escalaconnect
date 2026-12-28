import { router } from 'expo-router';

import { Grupo, ItemDeGrupo, Tela } from '../../lib/ui';

/** Ferramentas do líder (botão no topo da aba Liderança), agrupadas por assunto. */
export default function Ferramentas() {
  return (
    <Tela>
      <Grupo titulo="Eventos">
        <ItemDeGrupo
          icone="add-circle-outline"
          titulo="Criar evento"
          aoTocar={() => router.push('/lider/evento/novo')}
        />
        <ItemDeGrupo
          icone="calendar-outline"
          titulo="Gerar eventos em massa"
          aoTocar={() => router.push('/lider/evento/em-massa')}
        />
        <ItemDeGrupo
          icone="layers-outline"
          titulo="Funções em eventos"
          aoTocar={() => router.push('/lider/evento/funcoes')}
        />
      </Grupo>
      <Grupo titulo="Escala">
        <ItemDeGrupo icone="repeat-outline" titulo="Escala fixa" aoTocar={() => router.push('/lider/escala-fixa')} />
        <ItemDeGrupo icone="document-text-outline" titulo="Escala em PDF" aoTocar={() => router.push('/lider/pdf')} />
      </Grupo>
      <Grupo titulo="Equipe">
        <ItemDeGrupo
          icone="paper-plane-outline"
          titulo="Disponibilidade da equipe"
          aoTocar={() => router.push('/lider/disponibilidade')}
        />
        <ItemDeGrupo
          icone="megaphone-outline"
          titulo="Mandar comunicado"
          aoTocar={() => router.push('/lider/comunicados')}
        />
        <ItemDeGrupo icone="settings-outline" titulo="Gerenciar equipe" aoTocar={() => router.push('/lider/equipe')} />
      </Grupo>
    </Tela>
  );
}
