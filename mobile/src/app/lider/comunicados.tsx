import { router } from 'expo-router';
import { Pressable, Text, View } from 'react-native';

import { diaCurto } from '../../lib/datas';
import { numerosDoComunicado } from '../../lib/comunicados';
import { useComunicadosEnviados } from '../../lib/hooks';
import { useTema } from '../../lib/tema';
import { Botao, Cartao, Estado, Subtitulo, Suave, Tela } from '../../lib/ui';

/** Comunicados que o líder (ou admin) mandou, com o botão para escrever um novo. */
export default function Comunicados() {
  const { cores } = useTema();
  const consulta = useComunicadosEnviados();
  const enviados = consulta.data?.comunicados ?? [];
  return (
    <Tela aoAtualizar={() => consulta.refetch()}>
      <Botao titulo="Escrever comunicado" aoTocar={() => router.push('/lider/comunicado/novo')} />
      <Suave>
        Vai como notificação para quem tem o app e por e-mail para quem não tem. Fica também no sino de avisos.
      </Suave>
      <Estado consulta={consulta} vazio={enviados.length === 0 && 'Você ainda não mandou nenhum comunicado.'} />
      {enviados.length > 0 && <Subtitulo>Enviados</Subtitulo>}
      {enviados.map((c) => (
        <Pressable
          key={c.id}
          onPress={() => router.push({ pathname: '/comunicado/[id]', params: { id: c.id } })}
          accessibilityRole="button"
          style={({ pressed }) => pressed && { opacity: 0.7 }}>
          <Cartao style={{ gap: 4 }}>
            <Subtitulo>{c.titulo}</Subtitulo>
            <Suave>
              {c.para} · {diaCurto(c.criado_em)}
            </Suave>
            <Text numberOfLines={2} style={{ color: cores.texto, fontSize: 15, lineHeight: 21 }}>
              {c.texto}
            </Text>
            <View style={{ marginTop: 2 }}>
              <Suave>{numerosDoComunicado(c)}</Suave>
            </View>
          </Cartao>
        </Pressable>
      ))}
    </Tela>
  );
}
