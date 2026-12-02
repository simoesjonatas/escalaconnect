import { useEffect } from 'react';
import { View } from 'react-native';

import { useMarcarNovidadesVistas, useNovidades } from '../lib/hooks';
import { useTema } from '../lib/tema';
import { Cartao, Estado, Etiqueta, Subtitulo, Suave, Tela, Texto } from '../lib/ui';

/** "27/11/2026", sem depender do fuso (a data vem como "2026-11-27"). */
const dataCurta = (data: string) => data.split('-').reverse().join('/');

/** O que mudou no app e no site. Abrir a tela marca tudo como visto (as "Nova" continuam marcadas até sair). */
export default function Novidades() {
  const novidades = useNovidades();
  const marcar = useMarcarNovidadesVistas();
  const { cores } = useTema();
  const naoVistas = novidades.data?.nao_vistas ?? 0;
  const { mutate: marcarVistas } = marcar;

  useEffect(() => {
    if (naoVistas > 0) marcarVistas();
  }, [naoVistas, marcarVistas]);

  return (
    <Tela aoAtualizar={() => novidades.refetch()}>
      <Texto>O que mudou no app e no site, da mais nova para a mais antiga.</Texto>
      <Estado consulta={novidades} vazio={novidades.data?.novidades.length === 0 && 'Nenhuma novidade por enquanto.'} />
      {novidades.data?.novidades.map((novidade) => (
        <Cartao key={novidade.id} style={novidade.nova ? { borderColor: cores.primaria } : undefined}>
          {(novidade.nova || novidade.so_lideres) && (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
              {novidade.nova && <Etiqueta texto="Nova" cor={cores.primaria} />}
              {novidade.so_lideres && <Etiqueta texto="Liderança" cor={cores.neutra} />}
            </View>
          )}
          <Subtitulo>{novidade.titulo}</Subtitulo>
          <Texto>{novidade.texto}</Texto>
          <Suave>{dataCurta(novidade.data)}</Suave>
        </Cartao>
      ))}
    </Tela>
  );
}
