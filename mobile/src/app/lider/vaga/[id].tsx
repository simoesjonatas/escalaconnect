import Ionicons from '@expo/vector-icons/Ionicons';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Alert, Pressable, Text, View } from 'react-native';

import { periodo } from '../../../lib/datas';
import { semAcento } from '../../../lib/texto';
import { useAcaoDoLider, useEscalarNaVaga, useMudarEscala, useVaga } from '../../../lib/hooks';
import { useTema } from '../../../lib/tema';
import { Candidato } from '../../../lib/types';
import {
  Campo,
  Cartao,
  Erro,
  Estado,
  Etiqueta,
  Grupo,
  ItemDeGrupo,
  Rotulo,
  Suave,
  Subtitulo,
  Tela,
  Texto,
} from '../../../lib/ui';

/**
 * Escolher quem ocupa uma vaga em aberto: disponíveis primeiro, depois os demais membros da equipe.
 * Com impedimento ou troca à espera, o líder vê quem pode substituir antes de decidir: escolher
 * alguém aprova o pedido e escala a pessoa de uma vez. Se quem está ainda não confirmou, escolher
 * alguém troca a pessoa (quem sai recebe um aviso). Quem já confirmou não é trocado direto: o líder
 * tira a pessoa da escala (a vaga fica aberta para a equipe se oferecer) e escolhe depois. Dá também
 * para excluir a função do culto.
 */
export default function EscalarNaVaga() {
  const id = Number(useLocalSearchParams<{ id: string }>().id);
  const consulta = useVaga(id);
  const escalar = useEscalarNaVaga(id);
  const acao = useAcaoDoLider();
  const mudar = useMudarEscala(id);
  const [busca, setBusca] = useState('');
  const { cores } = useTema();
  const dados = consulta.data;

  const candidatos = (dados?.candidatos ?? []).filter((c) => semAcento(c.nome).includes(semAcento(busca.trim())));
  const pedido = dados?.pedido;
  // Já confirmou (sem pedido à espera): não troca direto; tira da escala ou exclui a função.
  const confirmada = !pedido && dados?.confirmada ? dados?.pessoa : null;
  // Está na escala e ainda não confirmou (sem pedido à espera): o líder pode trocar.
  const aConfirmar = !pedido && !confirmada ? dados?.pessoa : null;
  const nomeDoPedido = pedido?.tipo === 'impedimentos' ? 'o impedimento' : 'a troca';
  const ocupado = escalar.isPending || acao.isPending || mudar.isPending;
  // Quem dá para tirar da escala: está nela sem pedido à espera (com pedido, aprova-se o pedido).
  const quemSai = confirmada ?? aConfirmar;

  function confirmar(candidato: Candidato) {
    const aviso = candidato.ja_escalado_em
      ? `\n\nEssa pessoa já está escalada neste evento: ${candidato.ja_escalado_em}. Vai servir nas duas funções.`
      : candidato.disponivel || candidato.se_ofereceu
        ? ''
        : '\n\nEssa pessoa não marcou disponibilidade para este evento.';
    const pergunta = pedido
      ? `Aprovar ${nomeDoPedido} de ${pedido.pessoa.nome} e escalar ${candidato.nome} no lugar? Os dois recebem um aviso no app.`
      : aConfirmar
        ? `Tirar ${aConfirmar.nome} e escalar ${candidato.nome} no lugar? Os dois recebem um aviso no app.`
        : `Escalar ${candidato.nome} nesta vaga? A pessoa recebe um aviso no app.`;
    Alert.alert(aConfirmar ? 'Trocar pessoa' : 'Escalar', `${pergunta}${aviso}`, [
      { text: 'Voltar', style: 'cancel' },
      {
        text: aConfirmar ? 'Trocar' : 'Escalar',
        onPress: () =>
          escalar.mutate(
            { usuarioId: candidato.id, mesmoEvento: !!candidato.ja_escalado_em },
            {
              onSuccess: () => {
                Alert.alert('Pronto', `${candidato.nome} está na escala e recebeu um aviso no app.`);
                router.back();
              },
            },
          ),
      },
    ]);
  }

  /** Decidir o pedido sem escolher substituto: aprovar deixa a vaga aberta aqui mesmo; recusar volta. */
  function decidir(qual: 'aprovar' | 'recusar') {
    if (!pedido) return;
    const aprovar = qual === 'aprovar';
    Alert.alert(
      aprovar ? 'Aprovar sem substituto' : 'Recusar pedido',
      aprovar
        ? `${pedido.pessoa.nome} sai da escala e a vaga fica aberta.`
        : `${pedido.pessoa.nome} continua escalado e será avisado.`,
      [
        { text: 'Voltar', style: 'cancel' },
        {
          text: aprovar ? 'Aprovar' : 'Recusar',
          style: aprovar ? 'default' : 'destructive',
          onPress: () =>
            acao.mutate(
              { tipo: pedido.tipo, id: pedido.id, acao: qual },
              { onSuccess: () => (aprovar ? void consulta.refetch() : router.back()) },
            ),
        },
      ],
    );
  }

  function tirar() {
    if (!quemSai || !dados) return;
    Alert.alert(
      'Tirar da escala',
      `${quemSai.nome} sai de ${dados.vaga.funcao} e recebe um aviso no app. A vaga fica em aberto: quem é da equipe pode se oferecer, e você escolhe depois.`,
      [
        { text: 'Voltar', style: 'cancel' },
        {
          text: 'Tirar',
          style: 'destructive',
          onPress: () => mudar.mutate('tirar', { onSuccess: () => void consulta.refetch() }),
        },
      ],
    );
  }

  function excluir() {
    if (!dados) return;
    const pessoa = pedido?.pessoa ?? dados.pessoa;
    Alert.alert(
      'Excluir função',
      `${dados.vaga.funcao} sai deste culto${pessoa ? ` e ${pessoa.nome} recebe um aviso no app` : ''}. Não dá para desfazer.`,
      [
        { text: 'Voltar', style: 'cancel' },
        {
          text: 'Excluir',
          style: 'destructive',
          onPress: () => mudar.mutate('excluir', { onSuccess: () => router.back() }),
        },
      ],
    );
  }

  return (
    <Tela aoAtualizar={() => consulta.refetch()}>
      <Stack.Screen
        options={{ title: confirmada ? 'Escala' : pedido || aConfirmar ? 'Quem pode substituir' : 'Escalar na vaga' }}
      />
      <Estado consulta={consulta} />
      {dados && (
        <>
          <Cartao>
            {pedido ? (
              <Etiqueta
                texto={pedido.tipo === 'impedimentos' ? 'Impedimento' : 'Troca pedida'}
                cor={pedido.tipo === 'impedimentos' ? cores.perigo : cores.neutra}
              />
            ) : confirmada ? (
              <Etiqueta texto="Confirmada" cor={cores.confirmada} />
            ) : aConfirmar ? (
              <Etiqueta texto="A confirmar" cor={cores.pendente} />
            ) : (
              <Etiqueta texto="Vaga em aberto" cor={cores.pendente} />
            )}
            <Subtitulo>{dados.vaga.evento.nome}</Subtitulo>
            <Texto>{periodo(dados.vaga.evento.data_inicio, dados.vaga.evento.data_fim)}</Texto>
            <Suave>
              {dados.vaga.funcao} · {dados.vaga.equipe}
              {pedido ? ` · ${pedido.pessoa.nome}` : quemSai ? ` · ${quemSai.nome}` : ''}
            </Suave>
            {!!pedido?.motivo && <Texto>Motivo: {pedido.motivo}</Texto>}
            {aConfirmar && (
              <Texto>{aConfirmar.nome} ainda não confirmou. Se quiser, escolha outra pessoa abaixo.</Texto>
            )}
            {confirmada && (
              <Texto>
                {confirmada.nome} já confirmou. Para colocar outra pessoa, tire {confirmada.nome} da escala: a vaga fica
                aberta e você escolhe depois.
              </Texto>
            )}
          </Cartao>

          <Grupo titulo="Mudar a escala">
            {quemSai && (
              <ItemDeGrupo
                icone="person-remove-outline"
                titulo={`Tirar ${quemSai.nome} e deixar a vaga aberta`}
                carregando={mudar.isPending && mudar.variables === 'tirar'}
                aoTocar={() => !ocupado && tirar()}
              />
            )}
            <ItemDeGrupo
              icone="trash-outline"
              titulo="Excluir esta função do culto"
              perigo
              carregando={mudar.isPending && mudar.variables === 'excluir'}
              aoTocar={() => !ocupado && excluir()}
            />
          </Grupo>

          {pedido && (
            <Grupo titulo="Decidir sem substituto">
              <ItemDeGrupo
                icone="checkmark-circle-outline"
                titulo="Aprovar e deixar a vaga aberta"
                carregando={acao.isPending && acao.variables?.acao === 'aprovar'}
                aoTocar={() => !ocupado && decidir('aprovar')}
              />
              <ItemDeGrupo
                icone="close-circle-outline"
                titulo={`Recusar ${nomeDoPedido}`}
                perigo
                carregando={acao.isPending && acao.variables?.acao === 'recusar'}
                aoTocar={() => !ocupado && decidir('recusar')}
              />
            </Grupo>
          )}

          <Erro erro={escalar.error ?? acao.error ?? mudar.error} />

          {!confirmada && (pedido || aConfirmar) && (
            <Rotulo style={{ marginTop: 4, marginLeft: 4 }}>
              {pedido ? 'Quem pode substituir · tocar aprova e escala' : 'Quem pode substituir · tocar troca a pessoa'}
            </Rotulo>
          )}

          {!confirmada && dados.candidatos.length > 6 && (
            <Campo
              rotulo="Buscar pessoa"
              value={busca}
              onChangeText={setBusca}
              placeholder="Nome"
              autoCorrect={false}
            />
          )}

          {!confirmada && candidatos.length === 0 && (
            <Suave style={{ textAlign: 'center' }}>
              {busca ? 'Ninguém encontrado com esse nome.' : 'A equipe não tem outros membros para escalar.'}
            </Suave>
          )}

          {!confirmada &&
            candidatos.map((candidato) => (
              <Pressable
                key={candidato.id}
                onPress={() => confirmar(candidato)}
                disabled={ocupado}
                accessibilityRole="button"
                style={({ pressed }) => (pressed || ocupado) && { opacity: 0.6 }}>
                <Cartao>
                  {candidato.se_ofereceu && <Etiqueta texto="Se ofereceu" cor={cores.confirmada} />}
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                    <Subtitulo style={{ flex: 1 }}>{candidato.nome}</Subtitulo>
                    {/* Outro caminho: ver os dias que a pessoa escolheu e escalar em outro (só se tiver algum). */}
                    {candidato.tem_dias !== false && (
                      <Pressable
                        onPress={() => router.push({ pathname: '/lider/pessoa/[id]', params: { id: candidato.id } })}
                        hitSlop={10}
                        accessibilityRole="link"
                        accessibilityLabel={`Ver os dias que ${candidato.nome} marcou`}
                        style={({ pressed }) => [
                          { flexDirection: 'row', alignItems: 'center', gap: 4 },
                          pressed && { opacity: 0.6 },
                        ]}>
                        <Ionicons name="calendar-outline" size={16} color={cores.primaria} />
                        <Text style={{ color: cores.primaria, fontSize: 14, fontWeight: '600' }}>Dias</Text>
                      </Pressable>
                    )}
                  </View>
                  {candidato.ja_escalado_em ? (
                    // Já serve em outra função do evento: o líder pode escalar mesmo assim, confirmando.
                    <Texto style={{ color: cores.pendente, fontWeight: '600' }}>
                      Já escalado neste evento: {candidato.ja_escalado_em}
                    </Texto>
                  ) : (
                    /* Quem se ofereceu para a vaga já disse que pode, mesmo sem ter marcado disponibilidade. */
                    <Texto
                      style={{
                        color: candidato.disponivel || candidato.se_ofereceu ? cores.confirmada : cores.textoSuave,
                        fontWeight: '600',
                      }}>
                      {candidato.disponivel
                        ? 'Disponível'
                        : candidato.se_ofereceu
                          ? 'Quer servir nesta vaga'
                          : 'Sem disponibilidade marcada'}
                    </Texto>
                  )}
                  <Suave>
                    {candidato.servicos_no_mes === 0
                      ? 'Ainda não serve neste mês'
                      : `Já serve ${candidato.servicos_no_mes}x neste mês`}
                  </Suave>
                </Cartao>
              </Pressable>
            ))}
        </>
      )}
    </Tela>
  );
}
