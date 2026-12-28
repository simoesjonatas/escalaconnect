import { useLocalSearchParams } from 'expo-router';
import { Text, View } from 'react-native';

import { numerosDoComunicado } from '../../lib/comunicados';
import { diaPorExtenso, hora } from '../../lib/datas';
import { useComunicado } from '../../lib/hooks';
import { useTema } from '../../lib/tema';
import { Cartao, Estado, Suave, Tela, Titulo } from '../../lib/ui';

/** Um comunicado do líder ou da administração, com o texto inteiro (abre pelo push ou pelo sino). */
export default function VerComunicado() {
  const { cores } = useTema();
  const { id } = useLocalSearchParams<{ id: string }>();
  const consulta = useComunicado(Number(id));
  const c = consulta.data;
  return (
    <Tela aoAtualizar={() => consulta.refetch()}>
      <Estado consulta={consulta} />
      {c && (
        <Cartao style={{ gap: 10 }}>
          <View style={{ gap: 2 }}>
            <Titulo>{c.titulo}</Titulo>
            <Suave>{c.remetente}</Suave>
            <Suave>
              {diaPorExtenso(c.criado_em)} às {hora(c.criado_em)} · para{' '}
              {c.para.startsWith('Equipe') ? c.para : c.para.toLowerCase()}
            </Suave>
          </View>
          <Text selectable style={{ color: cores.texto, fontSize: 16, lineHeight: 23 }}>
            {c.texto}
          </Text>
          {c.meu && <Suave style={{ marginTop: 4 }}>{numerosDoComunicado(c)}</Suave>}
        </Cartao>
      )}
    </Tela>
  );
}
