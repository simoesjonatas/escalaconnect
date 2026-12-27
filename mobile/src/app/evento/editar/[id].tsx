import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Alert, View } from 'react-native';

import { CampoDeDataHora, juntar } from '../../../lib/data-hora';
import { periodo } from '../../../lib/datas';
import { useEventoParaEditar, useMudarEvento } from '../../../lib/hooks';
import { Botao, Campo, Cartao, Erro, Estado, Rotulo, Suave, Tela } from '../../../lib/ui';

/**
 * Editar um evento (nome, início e fim) ou excluí-lo, como no site. O admin mexe em qualquer evento;
 * o líder, nos eventos da equipe dele. A equipe do evento não muda por aqui.
 */
export default function EditarEvento() {
  const id = Number(useLocalSearchParams<{ id: string }>().id);
  const consulta = useEventoParaEditar(id);
  const mudar = useMudarEvento(id);
  const evento = consulta.data;
  const [nome, setNome] = useState('');
  const [inicio, setInicio] = useState(new Date());
  const [fim, setFim] = useState(new Date());

  // Preenche o formulário quando o evento chega.
  useEffect(() => {
    if (!evento) return;
    setNome(evento.nome);
    setInicio(new Date(evento.data_inicio));
    setFim(new Date(evento.data_fim));
  }, [evento]);

  const fimInvalido = fim <= inicio;
  const mudou =
    !!evento &&
    (nome.trim() !== evento.nome ||
      inicio.getTime() !== new Date(evento.data_inicio).getTime() ||
      fim.getTime() !== new Date(evento.data_fim).getTime());

  // Mudar o início leva o fim junto, mantendo a duração (como na criação).
  function mudarInicio(novo: Date) {
    setFim(new Date(fim.getTime() + (novo.getTime() - inicio.getTime())));
    setInicio(novo);
  }

  function salvar() {
    mudar.mutate(
      { tipo: 'salvar', nome: nome.trim(), data_inicio: inicio.toISOString(), data_fim: fim.toISOString() },
      { onSuccess: () => router.back() },
    );
  }

  function excluir() {
    if (!evento) return;
    const junto = [
      evento.funcoes ? `${evento.funcoes} ${evento.funcoes === 1 ? 'função' : 'funções'} da escala` : '',
      evento.escalados ? `${evento.escalados} ${evento.escalados === 1 ? 'pessoa escalada' : 'pessoas escaladas'}` : '',
    ].filter(Boolean);
    Alert.alert(
      'Excluir evento',
      `Excluir "${evento.nome}" (${periodo(evento.data_inicio, evento.data_fim)})?` +
        (junto.length ? ` Vão junto: ${junto.join(' e ')}, as disponibilidades e o chat.` : '') +
        ' Não dá para desfazer.',
      [
        { text: 'Voltar', style: 'cancel' },
        {
          text: 'Excluir',
          style: 'destructive',
          // As telas do evento excluído não existem mais: volta para o início das abas.
          onPress: () => mudar.mutate({ tipo: 'excluir' }, { onSuccess: () => router.dismissAll() }),
        },
      ],
    );
  }

  return (
    <Tela>
      <Estado consulta={consulta} />
      {evento && (
        <>
          <Cartao style={{ gap: 14 }}>
            <Campo rotulo="Nome" value={nome} onChangeText={setNome} />
            <View style={{ gap: 8 }}>
              <Rotulo>Data de início</Rotulo>
              <CampoDeDataHora
                rotulo="Dia"
                modo="date"
                valor={inicio}
                aoMudar={(d) => mudarInicio(juntar(d, inicio))}
              />
              <CampoDeDataHora
                rotulo="Hora"
                modo="time"
                valor={inicio}
                aoMudar={(h) => mudarInicio(juntar(inicio, h))}
              />
            </View>
            <View style={{ gap: 8 }}>
              <Rotulo>Data de fim</Rotulo>
              <CampoDeDataHora
                rotulo="Dia"
                modo="date"
                valor={fim}
                minimo={inicio}
                aoMudar={(d) => setFim(juntar(d, fim))}
              />
              <CampoDeDataHora rotulo="Hora" modo="time" valor={fim} aoMudar={(h) => setFim(juntar(fim, h))} />
              {fimInvalido && <Suave>A data de fim precisa ser depois do início.</Suave>}
            </View>
            <Suave>Equipe: {evento.equipe ?? 'Público (todos podem ver)'}</Suave>
          </Cartao>
          <Erro erro={mudar.error} />
          <Botao
            titulo="Salvar alterações"
            desabilitado={!nome.trim() || fimInvalido || !mudou}
            carregando={mudar.isPending && mudar.variables?.tipo === 'salvar'}
            aoTocar={salvar}
          />
          <Botao
            titulo="Excluir evento"
            variante="perigo"
            carregando={mudar.isPending && mudar.variables?.tipo === 'excluir'}
            aoTocar={excluir}
          />
        </>
      )}
    </Tela>
  );
}
