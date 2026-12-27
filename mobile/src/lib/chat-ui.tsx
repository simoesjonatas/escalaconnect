import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { Text, View } from 'react-native';

import { useChatDoCulto } from './hooks';
import { useTema } from './tema';
import { Grupo, ItemDeGrupo } from './ui';

/**
 * Entrada para o chat do culto (na escala do voluntário, no culto do líder e na escala do evento), com as
 * mensagens não lidas.
 * Não aparece para quem não serve no culto nem depois que a conversa foi apagada.
 */
export function EntradaDoChat({ eventoId }: { eventoId: number | undefined }) {
  const chat = useChatDoCulto(eventoId);
  const { cores } = useTema();
  if (!eventoId || !chat.data) return null;
  const naoLidas = chat.data.conversas.reduce((total, c) => total + c.nao_lidas, 0);
  return (
    <Grupo>
      <ItemDeGrupo
        icone="chatbubbles-outline"
        titulo={
          chat.data.bloqueado
            ? 'Chat do culto (bloqueado)'
            : chat.data.aberta
              ? 'Chat do culto'
              : 'Chat do culto (só leitura)'
        }
        aoTocar={() => router.push({ pathname: '/chat/[id]', params: { id: eventoId } })}
        direita={
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
            {naoLidas > 0 && (
              <View
                style={{
                  minWidth: 22,
                  height: 22,
                  paddingHorizontal: 6,
                  borderRadius: 11,
                  alignItems: 'center',
                  justifyContent: 'center',
                  backgroundColor: cores.primaria,
                }}>
                <Text style={{ color: cores.sobrePrimaria, fontSize: 12, fontWeight: '700' }}>{naoLidas}</Text>
              </View>
            )}
            <Ionicons name="chevron-forward" size={18} color={cores.textoSuave} />
          </View>
        }
      />
    </Grupo>
  );
}

/** Admin, ou líder da equipe do evento: abre a edição do evento (nome, data e hora, excluir). */
export function EntradaDeEditarEvento({ eventoId, pode }: { eventoId: number; pode?: boolean }) {
  if (!pode) return null;
  return (
    <Grupo>
      <ItemDeGrupo
        icone="create-outline"
        titulo="Editar ou excluir o evento"
        aoTocar={() => router.push({ pathname: '/evento/editar/[id]', params: { id: eventoId } })}
      />
    </Grupo>
  );
}
