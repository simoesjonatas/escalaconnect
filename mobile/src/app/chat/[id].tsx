import Ionicons from '@expo/vector-icons/Ionicons';
import { useLocalSearchParams } from 'expo-router';
import { useHeaderHeight } from 'expo-router/react-navigation';
import { ReactNode, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Animated,
  FlatList,
  KeyboardAvoidingView,
  Keyboard,
  PanResponder,
  Platform,
  Share,
  Pressable,
  Switch,
  Text,
  TextInput,
  TextStyle,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '../../lib/auth';
import { chaveDoDia, diaCurto, hora } from '../../lib/datas';
import { ChipsDeEscolha } from '../../lib/formulario-lider';
import { useAcaoNoChat, useChatDoCulto, useMensagensDoChat } from '../../lib/hooks';
import { useTema } from '../../lib/tema';
import { contemTudo } from '../../lib/texto';
import { MensagemDoChat, Pessoa } from '../../lib/types';
import { Avatar, Erro, Estado, Suave } from '../../lib/ui';

const escapar = (texto: string) => texto.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** O texto com os "@Nome" dos marcados em destaque. */
function TextoComMencoes({ texto, mencoes, estilo }: { texto: string; mencoes: Pessoa[]; estilo: TextStyle }) {
  if (!mencoes.length) return <>{texto}</>;
  // Nomes mais longos primeiro: "@Ana Paula" não vira "@Ana" + " Paula".
  const nomes = [...new Set(mencoes.map((m) => m.nome))].sort((a, b) => b.length - a.length).map(escapar);
  const partes = texto.split(new RegExp(`(@(?:${nomes.join('|')}))`, 'g'));
  return (
    <>
      {partes.map((parte, i) =>
        i % 2 === 1 ? (
          <Text key={i} style={estilo}>
            {parte}
          </Text>
        ) : (
          parte
        ),
      )}
    </>
  );
}

/** Termo depois do "@" que está sendo digitado no fim do texto ("@ma" → "ma"); null se não há. */
function mencaoEmAndamento(texto: string) {
  const achou = /(^|\s)@([^\s@]*)$/.exec(texto);
  return achou ? achou[2] : null;
}

/** Distância (pontos) que a mensagem precisa ser arrastada para a direita para virar resposta. */
const ARRASTE_PARA_RESPONDER = 60;

/**
 * Arrastar para a direita responde a mensagem (como no WhatsApp). Só pega o gesto horizontal: a rolagem
 * vertical da conversa continua normal. Feito com PanResponder, sem biblioteca nativa nova.
 */
function Arrastavel({
  children,
  aoResponder,
  lado,
}: {
  children: ReactNode;
  aoResponder: () => void;
  lado: 'flex-start' | 'flex-end';
}) {
  const { cores } = useTema();
  const x = useRef(new Animated.Value(0)).current;
  const responder = useRef(aoResponder);
  responder.current = aoResponder;
  const voltar = () => Animated.spring(x, { toValue: 0, useNativeDriver: true, bounciness: 6 }).start();
  const gesto = useRef(
    PanResponder.create({
      // "Capture": pega o arraste horizontal antes do balão (toque longo) e da lista (rolagem vertical).
      onMoveShouldSetPanResponderCapture: (_, g) => g.dx > 10 && Math.abs(g.dx) > Math.abs(g.dy) * 2,
      onPanResponderMove: (_, g) => x.setValue(Math.max(0, Math.min(g.dx, ARRASTE_PARA_RESPONDER + 20))),
      onPanResponderRelease: (_, g) => {
        if (g.dx >= ARRASTE_PARA_RESPONDER) responder.current();
        voltar();
      },
      onPanResponderTerminate: voltar,
      onPanResponderTerminationRequest: () => false,
    }),
  ).current;
  return (
    <Animated.View {...gesto.panHandlers} style={{ alignSelf: lado, maxWidth: '85%', transform: [{ translateX: x }] }}>
      <Animated.View
        pointerEvents="none"
        style={{
          position: 'absolute',
          left: -34,
          top: 0,
          bottom: 0,
          justifyContent: 'center',
          opacity: x.interpolate({
            inputRange: [0, ARRASTE_PARA_RESPONDER],
            outputRange: [0, 1],
            extrapolate: 'clamp',
          }),
        }}>
        <Ionicons name="arrow-undo" size={20} color={cores.textoSuave} />
      </Animated.View>
      {children}
    </Animated.View>
  );
}

/** A mensagem respondida, citada (em cima do balão ou acima do campo enquanto se escreve). */
function Citacao({
  citada,
  sobreVerde,
  aoTocar,
  aoFechar,
}: {
  citada: { autor: Pessoa; texto: string };
  sobreVerde?: boolean;
  aoTocar?: () => void;
  aoFechar?: () => void;
}) {
  const { cores } = useTema();
  const corDoTexto = sobreVerde ? cores.sobrePrimaria : cores.texto;
  return (
    <Pressable
      onPress={aoTocar}
      disabled={!aoTocar}
      style={{
        flexDirection: 'row',
        alignItems: 'center',
        gap: 8,
        borderLeftWidth: 3,
        borderLeftColor: sobreVerde ? cores.sobrePrimaria : cores.primaria,
        backgroundColor: sobreVerde ? 'rgba(0,0,0,0.08)' : cores.fundo,
        borderRadius: 8,
        paddingHorizontal: 10,
        paddingVertical: 6,
      }}>
      <View style={{ flex: aoFechar ? 1 : undefined, flexShrink: 1, gap: 1 }}>
        <Text
          style={{ fontSize: 13, fontWeight: '700', color: sobreVerde ? corDoTexto : cores.primaria }}
          numberOfLines={1}>
          {aoFechar ? `Respondendo a ${citada.autor.nome}` : citada.autor.nome}
        </Text>
        <Text style={{ fontSize: 13, color: corDoTexto, opacity: 0.8 }} numberOfLines={2}>
          {citada.texto}
        </Text>
      </View>
      {aoFechar && (
        <Pressable onPress={aoFechar} hitSlop={10} accessibilityRole="button" accessibilityLabel="Cancelar resposta">
          <Ionicons name="close" size={20} color={cores.textoSuave} />
        </Pressable>
      )}
    </Pressable>
  );
}

/** Balão de uma mensagem: as minhas à direita, as dos outros à esquerda com nome e equipe ou função. */
function Balao({
  mensagem,
  meuId,
  destacada,
  aoSegurar,
  aoResponder,
  aoIrParaOriginal,
}: {
  mensagem: MensagemDoChat;
  meuId?: number;
  destacada: boolean;
  aoSegurar: () => void;
  /** Sem ele (chat fechado ou bloqueado), arrastar não responde. */
  aoResponder?: () => void;
  aoIrParaOriginal: (id: number) => void;
}) {
  const { cores } = useTema();
  const meMarcou = !mensagem.minha && mensagem.mencoes?.some((m) => m.id === meuId);
  const enviando = mensagem.id < 0;
  const hoje = chaveDoDia(new Date()) === chaveDoDia(mensagem.criada_em);
  const quando = enviando ? 'Enviando…' : hoje ? hora(mensagem.criada_em) : diaCurto(mensagem.criada_em);
  const lado = mensagem.minha ? 'flex-end' : 'flex-start';
  const conteudo = (
    <Pressable
      onLongPress={enviando ? undefined : aoSegurar}
      delayLongPress={350}
      style={{ opacity: enviando ? 0.6 : 1 }}>
      <View
        style={{
          paddingHorizontal: 12,
          paddingVertical: 8,
          borderRadius: 16,
          borderBottomRightRadius: mensagem.minha ? 4 : 16,
          borderBottomLeftRadius: mensagem.minha ? 16 : 4,
          backgroundColor: mensagem.minha ? cores.primaria : cores.cartao,
          borderWidth: mensagem.minha && !destacada ? 0 : meMarcou || destacada ? 2 : 1,
          borderColor: destacada ? cores.pendente : meMarcou ? cores.primaria : cores.borda,
          gap: 4,
        }}>
        {!mensagem.minha && (
          <Text style={{ fontSize: 13, fontWeight: '700', color: cores.texto }} numberOfLines={1}>
            {mensagem.autor.nome}
            {!!mensagem.rotulo && (
              <Text style={{ fontWeight: '400', color: cores.textoSuave }}> · {mensagem.rotulo}</Text>
            )}
          </Text>
        )}
        {mensagem.resposta_a && (
          <Citacao
            citada={mensagem.resposta_a}
            sobreVerde={mensagem.minha}
            aoTocar={() => aoIrParaOriginal(mensagem.resposta_a!.id)}
          />
        )}
        {/* Sem "selectable": a seleção nativa brigava com o toque longo; copiar fica no menu. */}
        <Text style={{ fontSize: 16, color: mensagem.minha ? cores.sobrePrimaria : cores.texto }}>
          <TextoComMencoes
            texto={mensagem.texto}
            mencoes={mensagem.mencoes ?? []}
            estilo={
              mensagem.minha
                ? { fontWeight: '700', textDecorationLine: 'underline' }
                : { fontWeight: '700', color: cores.primaria }
            }
          />
        </Text>
      </View>
      <Suave style={{ fontSize: 11, marginTop: 2, alignSelf: lado }}>{quando}</Suave>
    </Pressable>
  );
  if (enviando || !aoResponder) return <View style={{ alignSelf: lado, maxWidth: '85%' }}>{conteudo}</View>;
  return (
    <Arrastavel lado={lado} aoResponder={aoResponder}>
      {conteudo}
    </Arrastavel>
  );
}

/**
 * Chat do culto: a conversa do culto inteiro e a de cada equipe da pessoa. Todos os escalados escrevem
 * até o culto terminar; depois fica só para leitura e some 7 dias depois. Cada um pode silenciar os
 * avisos de uma conversa. Atualiza sozinho a cada poucos segundos com a tela aberta.
 */
export default function ChatDoCulto() {
  const { id, equipe } = useLocalSearchParams<{ id: string; equipe?: string }>();
  const eventoId = Number(id);
  const [equipeId, setEquipeId] = useState<number | null>(equipe ? Number(equipe) : null);
  const chat = useChatDoCulto(eventoId, true);
  const conversa = useMensagensDoChat(eventoId, equipeId);
  const acao = useAcaoNoChat(eventoId, equipeId);
  const { cores } = useTema();
  const alturaDoTopo = useHeaderHeight();
  const { bottom: barraDoSistema } = useSafeAreaInsets();
  const [texto, setTexto] = useState('');
  const [marcados, setMarcados] = useState<Pessoa[]>([]);
  // Depois de escolher alguém no "@", o cursor vai para o fim do texto (senão fica onde estava o "@").
  const [cursor, setCursor] = useState<{ start: number; end: number }>();
  const [tecladoAberto, setTecladoAberto] = useState(false);
  const meuId = useAuth().usuario?.id;
  const [respondendo, setRespondendo] = useState<MensagemDoChat | null>(null);
  const [destacada, setDestacada] = useState<number | null>(null);
  const campo = useRef<TextInput>(null);
  const lista = useRef<FlatList<MensagemDoChat>>(null);

  useEffect(() => {
    const [abrir, fechar] =
      Platform.OS === 'ios' ? ['keyboardWillShow', 'keyboardWillHide'] : ['keyboardDidShow', 'keyboardDidHide'];
    const inscricoes = [
      Keyboard.addListener(abrir as 'keyboardDidShow', () => setTecladoAberto(true)),
      Keyboard.addListener(fechar as 'keyboardDidHide', () => setTecladoAberto(false)),
    ];
    return () => inscricoes.forEach((i) => i.remove());
  }, []);

  const dados = conversa.data;
  const atual = chat.data?.conversas.find((c) => (c.equipe?.id ?? null) === equipeId);
  const silenciada = dados?.silenciada ?? atual?.silenciada ?? false;
  const aberta = dados?.aberta ?? chat.data?.aberta ?? true;
  const bloqueado = dados?.bloqueado ?? chat.data?.bloqueado ?? false;
  // Escreve (e responde) só com o culto em andamento e o chat sem bloqueio da administração.
  const podeEscrever = aberta && !bloqueado;
  const termo = mencaoEmAndamento(texto);
  const sugestoes = termo === null ? [] : (dados?.pessoas ?? []).filter((p) => contemTudo(p.nome, termo)).slice(0, 5);
  // Lista invertida: a mais nova primeiro (fica embaixo na tela).
  const invertidas = [...(dados?.mensagens ?? [])].reverse();

  function responder(mensagem: MensagemDoChat) {
    setRespondendo(mensagem);
    campo.current?.focus();
  }

  /** Tocar na citação: rola até a mensagem original e a destaca por um instante. */
  function irParaOriginal(id: number) {
    const indice = invertidas.findIndex((m) => m.id === id);
    if (indice < 0) return;
    lista.current?.scrollToIndex({ index: indice, viewPosition: 0.5, animated: true });
    setDestacada(id);
    setTimeout(() => setDestacada((atual) => (atual === id ? null : atual)), 1500);
  }

  /** Admin: bloquear deixa todas as conversas do culto só para leitura (pergunta antes). */
  function bloquear(valor: boolean) {
    if (!valor) return acao.mutate({ tipo: 'bloquear', bloqueado: false });
    Alert.alert(
      'Bloquear o chat do culto',
      'Ninguém vai conseguir escrever nas conversas deste culto até você desbloquear. As mensagens continuam visíveis.',
      [
        { text: 'Voltar', style: 'cancel' },
        { text: 'Bloquear', style: 'destructive', onPress: () => acao.mutate({ tipo: 'bloquear', bloqueado: true }) },
      ],
    );
  }

  /** Toque longo: responder, copiar (pela folha de compartilhar, que tem "Copiar") ou apagar (quando pode). */
  function segurar(mensagem: MensagemDoChat) {
    Alert.alert('Mensagem', mensagem.texto.length > 80 ? `${mensagem.texto.slice(0, 80)}…` : mensagem.texto, [
      ...(podeEscrever ? [{ text: 'Responder', onPress: () => responder(mensagem) }] : []),
      { text: 'Copiar ou compartilhar', onPress: () => Share.share({ message: mensagem.texto }) },
      ...(mensagem.pode_apagar
        ? [{ text: 'Apagar', style: 'destructive' as const, onPress: () => apagar(mensagem) }]
        : []),
      { text: 'Voltar', style: 'cancel' as const },
    ]);
  }

  /** Troca o "@termo" digitado por "@Nome " e guarda quem foi marcado. */
  function marcar(pessoa: Pessoa) {
    const novo = texto.replace(/@([^\s@]*)$/, `@${pessoa.nome} `);
    setTexto(novo);
    setCursor({ start: novo.length, end: novo.length });
    setMarcados((atuais) => (atuais.some((p) => p.id === pessoa.id) ? atuais : [...atuais, pessoa]));
  }

  function enviar() {
    const mensagem = texto.trim();
    if (!mensagem) return;
    // Só vale a marcação que continua no texto (a pessoa pode ter apagado o "@Nome").
    const comMencao = marcados.filter((p) => mensagem.includes(`@${p.nome}`));
    // O campo limpa na hora (a mensagem aparece como "Enviando…"); se falhar, o texto volta.
    const resposta = respondendo;
    setTexto('');
    setMarcados([]);
    setRespondendo(null);
    acao.mutateAsync({ tipo: 'enviar', texto: mensagem, marcados: comMencao, respondendo: resposta }).catch(() => {
      setTexto((atual) => atual || mensagem);
      setMarcados((atuais) => (atuais.length ? atuais : comMencao));
      setRespondendo((atual) => atual ?? resposta);
    });
  }

  function apagar(mensagem: MensagemDoChat) {
    Alert.alert(
      'Apagar mensagem',
      mensagem.minha ? 'Apagar a sua mensagem?' : `Apagar a mensagem de ${mensagem.autor.nome}?`,
      [
        { text: 'Voltar', style: 'cancel' },
        { text: 'Apagar', style: 'destructive', onPress: () => acao.mutate({ tipo: 'apagar', id: mensagem.id }) },
      ],
    );
  }

  if (!chat.data) {
    return (
      <View style={{ flex: 1, padding: 16, backgroundColor: cores.fundo }}>
        <Estado consulta={chat} />
      </View>
    );
  }

  return (
    <KeyboardAvoidingView
      style={{ flex: 1, backgroundColor: cores.fundo }}
      behavior="padding"
      keyboardVerticalOffset={alturaDoTopo}>
      <View style={{ padding: 12, gap: 10, borderBottomWidth: 1, borderBottomColor: cores.borda }}>
        <Suave>
          {chat.data.evento.nome} · {diaCurto(chat.data.evento.data_inicio)}
        </Suave>
        {chat.data.conversas.length > 1 && (
          <ChipsDeEscolha
            titulo=""
            opcoes={chat.data.conversas.map((c) => ({
              valor: c.equipe?.id ?? 0,
              rotulo: c.nao_lidas && (c.equipe?.id ?? null) !== equipeId ? `${c.titulo} · ${c.nao_lidas}` : c.titulo,
            }))}
            ativas={[equipeId ?? 0]}
            aoTocar={(valor) => {
              setEquipeId(valor || null);
              setRespondendo(null);
            }}
          />
        )}
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <Ionicons
            name={silenciada ? 'notifications-off-outline' : 'notifications-outline'}
            size={18}
            color={cores.textoSuave}
          />
          <Text style={{ flex: 1, color: cores.textoSuave, fontSize: 14 }}>
            {silenciada ? 'Conversa silenciada: sem avisos' : 'Silenciar os avisos desta conversa'}
          </Text>
          <Switch
            value={silenciada}
            disabled={acao.isPending && acao.variables?.tipo === 'silenciar'}
            onValueChange={(valor) => acao.mutate({ tipo: 'silenciar', silenciada: valor })}
            trackColor={{ true: cores.primaria }}
          />
        </View>
        {chat.data.pode_bloquear && (
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
            <Ionicons
              name={bloqueado ? 'lock-closed' : 'lock-open-outline'}
              size={18}
              color={bloqueado ? cores.perigo : cores.textoSuave}
            />
            <Text style={{ flex: 1, color: bloqueado ? cores.perigo : cores.textoSuave, fontSize: 14 }}>
              {bloqueado ? 'Chat bloqueado: ninguém escreve' : 'Bloquear o chat do culto (admin)'}
            </Text>
            <Switch
              value={bloqueado}
              disabled={acao.isPending && acao.variables?.tipo === 'bloquear'}
              onValueChange={bloquear}
              trackColor={{ true: cores.perigo }}
            />
          </View>
        )}
      </View>

      {conversa.isPending ? (
        <ActivityIndicator style={{ marginTop: 24 }} color={cores.primaria} />
      ) : (
        <FlatList
          ref={lista}
          inverted
          data={invertidas}
          onScrollToIndexFailed={({ index, averageItemLength }) => {
            // Ainda sem medida da linha: chega perto pela altura média e tenta de novo.
            lista.current?.scrollToOffset({ offset: index * averageItemLength, animated: true });
            setTimeout(() => lista.current?.scrollToIndex({ index, viewPosition: 0.5, animated: true }), 300);
          }}
          keyExtractor={(m) => String(m.id)}
          renderItem={({ item }) => (
            <Balao
              mensagem={item}
              meuId={meuId}
              destacada={destacada === item.id}
              aoSegurar={() => segurar(item)}
              aoResponder={podeEscrever ? () => responder(item) : undefined}
              aoIrParaOriginal={irParaOriginal}
            />
          )}
          contentContainerStyle={{ padding: 12, gap: 8, flexGrow: 1 }}
          keyboardDismissMode="interactive"
          keyboardShouldPersistTaps="handled"
          ListEmptyComponent={
            // A lista é invertida: o vazio também.
            <View style={{ flex: 1, justifyContent: 'center', transform: [{ scaleY: -1 }] }}>
              <Suave style={{ textAlign: 'center' }}>
                {podeEscrever
                  ? `Nenhuma mensagem ainda. Combine aqui o que for preciso com ${equipeId ? 'a equipe' : 'quem serve no culto'}.`
                  : 'Nenhuma mensagem nesta conversa.'}
              </Suave>
            </View>
          }
        />
      )}

      <View
        style={{
          paddingHorizontal: 12,
          paddingTop: 8,
          paddingBottom: 8 + (tecladoAberto ? 0 : barraDoSistema),
          borderTopWidth: 1,
          borderTopColor: cores.borda,
          backgroundColor: cores.cartao,
          gap: 6,
        }}>
        <Erro erro={acao.error ?? conversa.error} />
        {podeEscrever && respondendo && (
          <Citacao
            citada={respondendo}
            aoTocar={() => irParaOriginal(respondendo.id)}
            aoFechar={() => setRespondendo(null)}
          />
        )}
        {podeEscrever && sugestoes.length > 0 && (
          // Quem dá para marcar, filtrado pelo que foi digitado depois do "@".
          <View
            style={{
              borderRadius: 12,
              borderWidth: 1,
              borderColor: cores.borda,
              backgroundColor: cores.fundo,
              overflow: 'hidden',
            }}>
            {sugestoes.map((pessoa) => (
              <Pressable
                key={pessoa.id}
                onPress={() => marcar(pessoa)}
                accessibilityRole="button"
                style={({ pressed }) => ({
                  flexDirection: 'row',
                  alignItems: 'center',
                  gap: 10,
                  paddingHorizontal: 12,
                  paddingVertical: 8,
                  backgroundColor: pressed ? cores.cartao : undefined,
                })}>
                <Avatar nome={pessoa.nome} tamanho={28} />
                <Text style={{ fontSize: 15, fontWeight: '600', color: cores.texto }} numberOfLines={1}>
                  {pessoa.nome}
                </Text>
                {!!pessoa.rotulo && <Suave style={{ fontSize: 13, flexShrink: 1 }}>{pessoa.rotulo}</Suave>}
              </Pressable>
            ))}
          </View>
        )}
        {podeEscrever ? (
          <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: 8 }}>
            <TextInput
              ref={campo}
              value={texto}
              onChangeText={setTexto}
              selection={cursor}
              onSelectionChange={() => cursor && setCursor(undefined)}
              placeholder="Mensagem · use @ para marcar alguém"
              placeholderTextColor={cores.textoSuave}
              multiline
              maxLength={1000}
              style={{
                flex: 1,
                maxHeight: 120,
                minHeight: 40,
                paddingHorizontal: 14,
                paddingTop: 10,
                paddingBottom: 10,
                borderRadius: 20,
                borderWidth: 1,
                borderColor: cores.borda,
                backgroundColor: cores.fundo,
                color: cores.texto,
                fontSize: 16,
              }}
            />
            <Pressable
              onPress={enviar}
              disabled={!texto.trim()}
              accessibilityRole="button"
              accessibilityLabel="Enviar"
              hitSlop={8}
              style={({ pressed }) => ({
                width: 40,
                height: 40,
                borderRadius: 20,
                alignItems: 'center',
                justifyContent: 'center',
                backgroundColor: cores.primaria,
                opacity: !texto.trim() ? 0.4 : pressed ? 0.7 : 1,
              })}>
              <Ionicons name="send" size={18} color={cores.sobrePrimaria} />
            </Pressable>
          </View>
        ) : bloqueado && aberta ? (
          <Suave style={{ textAlign: 'center', paddingVertical: 4 }}>
            O chat deste culto foi bloqueado pela administração: dá para ler, mas não para escrever.
          </Suave>
        ) : (
          <Suave style={{ textAlign: 'center', paddingVertical: 4 }}>
            O culto terminou: a conversa ficou só para leitura e some em {diaCurto(chat.data.apaga_em).split(' ·')[0]}.
          </Suave>
        )}
      </View>
    </KeyboardAvoidingView>
  );
}
