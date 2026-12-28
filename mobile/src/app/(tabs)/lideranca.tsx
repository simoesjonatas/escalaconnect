import Ionicons from '@expo/vector-icons/Ionicons';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Alert, Pressable, Text, View } from 'react-native';

import { diaCurto } from '../../lib/datas';
import {
  aplicar,
  CartaoDeFiltros,
  escolher,
  Filtro,
  filtrosDeEquipe,
  filtrosDePeriodo,
  TODOS,
} from '../../lib/filtros';
import { AcaoDoLider, useAcaoDoLider, useCultos, usePendenciasDoLider, useVagas } from '../../lib/hooks';
import { Cores, useTema } from '../../lib/tema';
import { ContagemDoCulto, Culto, EscalaDaEquipe, PendenciasDoLider, Pessoa, Vaga } from '../../lib/types';
import { Botao, Cartao, Erro, Estado, Etiqueta, Linha, Segmentos, Suave, Subtitulo, Tela } from '../../lib/ui';

type Aba = 'pendencias' | 'cultos' | 'vagas';

const abrirVaga = (id: number) => router.push({ pathname: '/lider/vaga/[id]', params: { id } });

/** Uma pendência de qualquer tipo, já com os textos de cada lado da decisão. */
type Pendencia = {
  chave: string;
  pedido: Omit<AcaoDoLider, 'acao'>;
  tipo: { texto: string; cor: string };
  pessoa: Pessoa;
  equipe: { id: number; nome: string };
  escala?: EscalaDaEquipe;
  detalhe?: string;
  /** Atalho para decidir com mais contexto: quem pode substituir (impedimento e troca). */
  link?: { texto: string; abrir: () => void };
  aprovar: string;
  recusar: string;
};

const abrirCulto = (id: number) => router.push({ pathname: '/lider/culto/[id]', params: { id } });

/**
 * Junta impedimentos e trocas (por data do culto) e, por último, as candidaturas. As ofertas
 * "Quer servir" ficam fora (eram tantas que escondiam o resto): o líder escolhe na aba Vagas.
 */
function listarPendencias(dados: PendenciasDoLider, cores: Cores): Pendencia[] {
  const saida = (nome: string) => `${nome} sai da escala e a vaga fica aberta.`;
  const verSubstitutos = (escala: EscalaDaEquipe) => ({
    texto: 'Ver quem pode substituir',
    abrir: () => abrirVaga(escala.id),
  });
  const continua = (nome: string) => `${nome} continua escalado e será avisado.`;
  const comData = [
    ...dados.impedimentos.map((i) => ({
      chave: `i${i.id}`,
      pedido: { tipo: 'impedimentos' as const, id: i.id },
      tipo: { texto: 'Impedimento', cor: cores.perigo },
      pessoa: i.pessoa,
      equipe: { id: i.escala.equipe_id, nome: i.escala.equipe },
      escala: i.escala,
      detalhe: `Motivo: ${i.motivo}`,
      link: verSubstitutos(i.escala),
      aprovar: saida(i.pessoa.nome),
      recusar: continua(i.pessoa.nome),
    })),
    ...dados.trocas.map((t) => ({
      chave: `t${t.id}`,
      pedido: { tipo: 'trocas' as const, id: t.id },
      tipo: { texto: 'Troca', cor: cores.neutra },
      pessoa: t.pessoa,
      equipe: { id: t.escala.equipe_id, nome: t.escala.equipe },
      escala: t.escala,
      link: verSubstitutos(t.escala),
      aprovar: saida(t.pessoa.nome),
      recusar: continua(t.pessoa.nome),
    })),
  ].sort((a, b) => a.escala.evento.data_inicio.localeCompare(b.escala.evento.data_inicio));
  const candidaturas: Pendencia[] = dados.candidaturas.map((c) => ({
    chave: `c${c.id}`,
    pedido: { tipo: 'candidaturas', id: c.id },
    tipo: { texto: 'Candidatura', cor: cores.pendente },
    pessoa: c.pessoa,
    equipe: { id: c.equipe_id, nome: c.equipe },
    detalhe: `Quer entrar na equipe ${c.equipe}`,
    aprovar: `${c.pessoa.nome} passa a fazer parte da equipe ${c.equipe}.`,
    recusar: `O pedido de ${c.pessoa.nome} para a equipe ${c.equipe} será descartado.`,
  }));
  return [...comData, ...candidaturas];
}

const TIPOS_DE_PENDENCIA: Filtro<Pendencia>[] = (
  [
    ['impedimentos', 'Impedimentos'],
    ['trocas', 'Trocas'],
    ['candidaturas', 'Candidaturas'],
  ] as const
).map(([valor, rotulo]) => ({ valor, rotulo, aplica: (p: Pendencia) => p.pedido.tipo === valor }));

/** Pendências por tipo (impedimento, troca, candidatura) e, dentro dele, por equipe. */
function filtrarPendencias(pendencias: Pendencia[], equipe: string, tipo: string) {
  const porTipo = escolher(TIPOS_DE_PENDENCIA, pendencias, tipo);
  const doTipo = aplicar(pendencias, porTipo.ativo);
  const porEquipe = escolher(
    filtrosDeEquipe<Pendencia>(
      doTipo.map((p) => [p.equipe.id, p.equipe.nome]),
      (p, id) => p.equipe.id === id,
    ),
    doTipo,
    equipe,
    true,
  );
  return { porTipo, porEquipe, lista: aplicar(doTipo, porEquipe.ativo) };
}

/** Filtros dos cultos em sequência (equipe → período → situação): cada linha só oferece o que existe na anterior. */
function filtrarCultos(recebidos: Culto[], equipe: string, quando: string, situacao: string) {
  // Servidor anterior a esta versão não manda `por_equipe`: o filtro de equipe só não aparece.
  const cultos = recebidos.map((c) => ({ ...c, por_equipe: c.por_equipe ?? [] }));
  const porEquipe = escolher(
    filtrosDeEquipe<Culto>(
      cultos.flatMap((c) => c.por_equipe.map((e): [number, string] => [e.equipe_id, e.equipe])),
      (c, id) => c.por_equipe.some((e) => e.equipe_id === id),
    ),
    cultos,
    equipe,
    true,
  );
  // Com uma equipe escolhida, as contagens passam a ser só dela.
  const contagem = (c: Culto): ContagemDoCulto =>
    c.por_equipe.find((e) => String(e.equipe_id) === porEquipe.ativo?.valor) ?? c;
  const daEquipe = aplicar(cultos, porEquipe.ativo);
  const porPeriodo = escolher(
    filtrosDePeriodo<Culto>((c) => c.data_inicio),
    daEquipe,
    quando,
  );
  const doPeriodo = aplicar(daEquipe, porPeriodo.ativo);
  const porSituacao = escolher<Culto>(
    [
      { valor: 'confirmar', rotulo: 'Falta confirmar', aplica: (c) => contagem(c).pendentes > 0 },
      { valor: 'vagas', rotulo: 'Com vagas', aplica: (c) => contagem(c).vagas > 0 },
      { valor: 'completos', rotulo: 'Tudo certo', aplica: (c) => !contagem(c).pendentes && !contagem(c).vagas },
    ],
    doPeriodo,
    situacao,
  );
  return { porEquipe, porPeriodo, porSituacao, contagem, lista: aplicar(doPeriodo, porSituacao.ativo) };
}

function filtrarVagas(vagas: Vaga[], equipe: string, quando: string, situacao: string) {
  const porEquipe = escolher(
    filtrosDeEquipe<Vaga>(
      vagas.map((v) => [v.equipe_id, v.equipe]),
      (v, id) => v.equipe_id === id,
    ),
    vagas,
    equipe,
    true,
  );
  const daEquipe = aplicar(vagas, porEquipe.ativo);
  const porPeriodo = escolher(
    filtrosDePeriodo<Vaga>((v) => v.evento.data_inicio),
    daEquipe,
    quando,
  );
  const doPeriodo = aplicar(daEquipe, porPeriodo.ativo);
  const porSituacao = escolher<Vaga>(
    [
      { valor: 'ofertas', rotulo: 'Querem servir', aplica: (v) => (v.ofertas ?? 0) > 0 },
      { valor: 'disponiveis', rotulo: 'Com disponíveis', aplica: (v) => v.disponiveis > 0 },
      // Sem ninguém = nem oferta, nem disponibilidade: o líder precisa ir atrás de alguém.
      { valor: 'ninguem', rotulo: 'Sem ninguém', aplica: (v) => !v.ofertas && v.disponiveis === 0 },
    ],
    doPeriodo,
    situacao,
  );
  return { porEquipe, porPeriodo, porSituacao, lista: aplicar(doPeriodo, porSituacao.ativo) };
}

/** "Ana, Bruno e mais 2" (até 2 nomes). */
function nomesResumidos(nomes: string[], quantos = 2) {
  if (nomes.length <= quantos + 1) return nomes.join(nomes.length === 2 ? ' e ' : ', ').replace(/, ([^,]*)$/, ' e $1');
  return `${nomes.slice(0, quantos).join(', ')} e mais ${nomes.length - quantos}`;
}

/** "Ana e Bruno querem servir · 1 disponível"; quem se ofereceu vem antes da disponibilidade marcada. */
function resumoDaVaga(vaga: Vaga) {
  const ofertas = vaga.ofertas ?? 0;
  const nomes = (vaga.quem_ofereceu ?? []).map((nome) => nome.split(' ')[0]);
  const disponiveis = vaga.disponiveis
    ? `${vaga.disponiveis} ${vaga.disponiveis === 1 ? 'disponível' : 'disponíveis'}`
    : '';
  if (ofertas) {
    const quem = nomes.length
      ? `${nomesResumidos(nomes)} ${nomes.length === 1 ? 'quer' : 'querem'} servir`
      : ofertas === 1
        ? '1 quer servir'
        : `${ofertas} querem servir`;
    return [quem, disponiveis].filter(Boolean).join(' · ');
  }
  return disponiveis || 'Ninguém marcou disponibilidade';
}

/** Painel do líder em três abas: pendências para decidir, próximos cultos e vagas em aberto. */
export default function Lideranca() {
  const pendencias = usePendenciasDoLider();
  const cultos = useCultos();
  const vagas = useVagas();
  const acao = useAcaoDoLider();
  const { cores } = useTema();
  const [escolhida, setEscolhida] = useState<Aba>();
  // Equipe e período valem para Cultos e Vagas; a situação é de cada aba.
  const [equipe, setEquipe] = useState(TODOS);
  const [quando, setQuando] = useState(TODOS);
  const [situacaoDoCulto, setSituacaoDoCulto] = useState(TODOS);
  const [situacaoDaVaga, setSituacaoDaVaga] = useState(TODOS);
  const [tipoDaPendencia, setTipoDaPendencia] = useState(TODOS);
  // Push e caixa de avisos abrem a aba já em Pendências (ver lib/push.ts).
  const { aba: abaDoLink, t } = useLocalSearchParams<{ aba?: Aba; t?: string }>();
  useEffect(() => {
    if (abaDoLink) setEscolhida(abaDoLink);
  }, [abaDoLink, t]);

  const lista = pendencias.data ? listarPendencias(pendencias.data, cores) : [];
  // Abre em Pendências quando há algo para decidir; senão, em Cultos.
  const aba: Aba = escolhida ?? (pendencias.data && lista.length === 0 ? 'cultos' : 'pendencias');
  const consulta = { pendencias, cultos, vagas }[aba];
  const daPendencia = filtrarPendencias(lista, equipe, tipoDaPendencia);
  const doCulto = filtrarCultos(cultos.data ?? [], equipe, quando, situacaoDoCulto);
  const daVaga = filtrarVagas(vagas.data ?? [], equipe, quando, situacaoDaVaga);
  // Resumo do topo: o que pede atenção, com atalho para a aba (e os filtros) certa.
  const estaSemana = filtrosDePeriodo<Culto>((c) => c.data_inicio).find((f) => f.valor === 'semana')!;
  const aConfirmar = cultos.data?.filter(estaSemana.aplica).reduce((total, c) => total + c.pendentes, 0);
  function verAConfirmar() {
    setEscolhida('cultos');
    setEquipe(TODOS);
    setQuando('semana');
    setSituacaoDoCulto('confirmar');
  }

  function limparFiltros() {
    setEquipe(TODOS);
    setQuando(TODOS);
    setSituacaoDoCulto(TODOS);
    setSituacaoDaVaga(TODOS);
    setTipoDaPendencia(TODOS);
  }

  function decidir(item: Pendencia, qual: AcaoDoLider['acao']) {
    const aprovar = qual === 'aprovar';
    Alert.alert(aprovar ? 'Aprovar' : 'Recusar', aprovar ? item.aprovar : item.recusar, [
      { text: 'Voltar', style: 'cancel' },
      {
        text: aprovar ? 'Aprovar' : 'Recusar',
        style: aprovar ? 'default' : 'destructive',
        onPress: () =>
          acao.mutate(
            { ...item.pedido, acao: qual },
            {
              onSuccess: (resposta) => {
                if (!resposta?.vaga_id) return;
                const vagaId = resposta.vaga_id;
                Alert.alert('Vaga liberada', 'Quer escalar outra pessoa agora?', [
                  { text: 'Depois', style: 'cancel' },
                  { text: 'Escalar', onPress: () => abrirVaga(vagaId) },
                ]);
              },
            },
          ),
      },
    ]);
  }

  return (
    <Tela aoAtualizar={() => consulta.refetch()}>
      <Resumo
        itens={[
          {
            numero: pendencias.data ? lista.length : undefined,
            rotulo: lista.length === 1 ? 'pendência' : 'pendências',
            cor: cores.perigo,
            aoTocar: () => setEscolhida('pendencias'),
          },
          {
            numero: vagas.data?.length,
            rotulo: vagas.data?.length === 1 ? 'vaga' : 'vagas',
            cor: cores.pendente,
            aoTocar: () => setEscolhida('vagas'),
          },
          { numero: aConfirmar, rotulo: 'a confirmar\nesta semana', cor: cores.texto, aoTocar: verAConfirmar },
        ]}
      />
      <Segmentos
        opcoes={[
          { valor: 'pendencias', rotulo: 'Pendências', total: lista.length },
          { valor: 'cultos', rotulo: 'Cultos' },
          { valor: 'vagas', rotulo: 'Vagas', total: vagas.data?.length },
        ]}
        valor={aba}
        aoEscolher={setEscolhida}
      />

      {aba === 'pendencias' && (
        <>
          <Estado consulta={pendencias} />
          <Erro erro={acao.error} />
          {pendencias.data && lista.length === 0 && (
            <Cartao>
              <Subtitulo>Tudo em dia 🙌</Subtitulo>
              <Suave>Nenhum impedimento, troca ou candidatura esperando você.</Suave>
            </Cartao>
          )}
          {lista.length > 0 && (
            <CartaoDeFiltros
              titulo="Filtrar pendências"
              nome="pendências"
              linhas={[
                { titulo: 'Tipo', todos: 'Todas', escolha: daPendencia.porTipo, aoEscolher: setTipoDaPendencia },
                { titulo: 'Equipe', todos: 'Todas', escolha: daPendencia.porEquipe, aoEscolher: setEquipe },
              ]}
              total={lista.length}
              mostrando={daPendencia.lista.length}
              aoLimpar={limparFiltros}
              recolhivel
            />
          )}
          {daPendencia.lista.map((item) => {
            const emAndamento =
              acao.isPending && acao.variables?.tipo === item.pedido.tipo && acao.variables.id === item.pedido.id;
            return (
              <CartaoDePendencia
                key={item.chave}
                item={item}
                bloqueado={acao.isPending}
                carregando={emAndamento ? (acao.variables?.acao ?? null) : null}
                aoDecidir={(qual) => decidir(item, qual)}
              />
            );
          })}
        </>
      )}

      {aba === 'cultos' && (
        <>
          <Estado
            consulta={cultos}
            vazio={cultos.data?.length === 0 && 'Nenhum culto com escala da sua equipe nos próximos 60 dias.'}
          />
          <CartaoDeFiltros
            titulo="Filtrar cultos"
            nome="cultos"
            linhas={[
              { titulo: 'Equipe', todos: 'Todas', escolha: doCulto.porEquipe, aoEscolher: setEquipe },
              { titulo: 'Quando', todos: 'Qualquer data', escolha: doCulto.porPeriodo, aoEscolher: setQuando },
              { titulo: 'Situação', todos: 'Todos', escolha: doCulto.porSituacao, aoEscolher: setSituacaoDoCulto },
            ]}
            total={cultos.data?.length ?? 0}
            mostrando={doCulto.lista.length}
            aoLimpar={limparFiltros}
            recolhivel
          />
          {doCulto.lista.map((culto) => (
            <LinhaDeCulto key={culto.id} culto={culto} contagem={doCulto.contagem(culto)} />
          ))}
        </>
      )}

      {aba === 'vagas' && (
        <>
          <Estado consulta={vagas} vazio={vagas.data?.length === 0 && 'Nenhuma vaga em aberto nos próximos 60 dias.'} />
          <CartaoDeFiltros
            titulo="Filtrar vagas"
            nome="vagas"
            linhas={[
              { titulo: 'Equipe', todos: 'Todas', escolha: daVaga.porEquipe, aoEscolher: setEquipe },
              { titulo: 'Quando', todos: 'Qualquer data', escolha: daVaga.porPeriodo, aoEscolher: setQuando },
              { titulo: 'Situação', todos: 'Todas', escolha: daVaga.porSituacao, aoEscolher: setSituacaoDaVaga },
            ]}
            total={vagas.data?.length ?? 0}
            mostrando={daVaga.lista.length}
            aoLimpar={limparFiltros}
            recolhivel
          />
          {daVaga.lista.map((vaga) => (
            <Linha
              key={vaga.id}
              titulo={`${vaga.funcao} · ${vaga.evento.nome}`}
              detalhe={`${diaCurto(vaga.evento.data_inicio)} · ${vaga.equipe}`}
              status={resumoDaVaga(vaga)}
              corStatus={vaga.ofertas || vaga.disponiveis ? cores.confirmada : cores.pendente}
              aoTocar={() => abrirVaga(vaga.id)}
            />
          ))}
        </>
      )}
    </Tela>
  );
}

function CartaoDePendencia({
  item,
  bloqueado,
  carregando,
  aoDecidir,
}: {
  item: Pendencia;
  bloqueado: boolean;
  carregando: AcaoDoLider['acao'] | null;
  aoDecidir: (acao: AcaoDoLider['acao']) => void;
}) {
  const { cores } = useTema();
  return (
    <Cartao style={{ gap: 6 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <Subtitulo style={{ flex: 1 }}>{item.pessoa.nome}</Subtitulo>
        <Etiqueta {...item.tipo} />
      </View>
      {item.escala && (
        <Text numberOfLines={1} style={{ color: cores.textoSuave, fontSize: 13 }}>
          {item.escala.evento.nome} · {diaCurto(item.escala.evento.data_inicio)} · {item.escala.funcao}
        </Text>
      )}
      {!!item.detalhe && (
        <Text numberOfLines={2} style={{ color: cores.texto, fontSize: 14 }}>
          {item.detalhe}
        </Text>
      )}
      {item.link && (
        <Pressable
          onPress={item.link.abrir}
          hitSlop={6}
          accessibilityRole="link"
          style={({ pressed }) => [
            { flexDirection: 'row', alignItems: 'center', gap: 4 },
            pressed && { opacity: 0.6 },
          ]}>
          <Text style={{ color: cores.primaria, fontSize: 14, fontWeight: '600' }}>{item.link.texto}</Text>
          <Ionicons name="chevron-forward" size={14} color={cores.primaria} />
        </Pressable>
      )}
      <View style={{ flexDirection: 'row', gap: 8, marginTop: 4 }}>
        <View style={{ flex: 1 }}>
          <Botao
            titulo="Recusar"
            variante="secundario"
            carregando={carregando === 'recusar'}
            desabilitado={bloqueado}
            aoTocar={() => aoDecidir('recusar')}
          />
        </View>
        <View style={{ flex: 1 }}>
          <Botao
            titulo="Aprovar"
            carregando={carregando === 'aprovar'}
            desabilitado={bloqueado}
            aoTocar={() => aoDecidir('aprovar')}
          />
        </View>
      </View>
    </Cartao>
  );
}

/** Três números no topo da aba (pendências, vagas, a confirmar esta semana); tocar leva à aba certa. */
function Resumo({
  itens,
}: {
  itens: { numero: number | undefined; rotulo: string; cor: string; aoTocar: () => void }[];
}) {
  const { cores } = useTema();
  return (
    <Cartao style={{ flexDirection: 'row', paddingVertical: 10, paddingHorizontal: 4, gap: 0 }}>
      {itens.map((item, i) => (
        <Pressable
          key={i}
          onPress={item.aoTocar}
          accessibilityRole="button"
          accessibilityLabel={`${item.numero ?? 'carregando'} ${item.rotulo.replace('\n', ' ')}`}
          style={({ pressed }) => [
            { flex: 1, alignItems: 'center', gap: 2 },
            i > 0 && { borderLeftWidth: 1, borderLeftColor: cores.borda },
            pressed && { opacity: 0.6 },
          ]}>
          <Text style={{ fontSize: 22, fontWeight: '700', color: item.numero ? item.cor : cores.textoSuave }}>
            {item.numero ?? '–'}
          </Text>
          <Suave style={{ fontSize: 12, lineHeight: 15, textAlign: 'center' }}>{item.rotulo}</Suave>
        </Pressable>
      ))}
    </Cartao>
  );
}

/** Um culto na lista: nome, dia, confirmadas e etiquetas coloridas com o que falta. */
function LinhaDeCulto({ culto, contagem }: { culto: Culto; contagem: ContagemDoCulto }) {
  const { cores } = useTema();
  const completo = !contagem.pendentes && !contagem.vagas;
  const escalados = contagem.total - contagem.vagas;
  const detalhe = [
    diaCurto(culto.data_inicio),
    escalados ? `${contagem.confirmadas} de ${escalados} confirmada${escalados === 1 ? '' : 's'}` : null,
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <Pressable
      onPress={() => abrirCulto(culto.id)}
      accessibilityRole="button"
      style={({ pressed }) => pressed && { opacity: 0.7 }}>
      <Cartao style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
        <View style={{ flex: 1, gap: 6 }}>
          <View style={{ gap: 2 }}>
            <Subtitulo>{culto.nome}</Subtitulo>
            <Suave>{detalhe}</Suave>
          </View>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
            {contagem.vagas > 0 && (
              <Etiqueta texto={`${contagem.vagas} vaga${contagem.vagas === 1 ? '' : 's'}`} cor={cores.perigo} />
            )}
            {contagem.pendentes > 0 && <Etiqueta texto={`${contagem.pendentes} a confirmar`} cor={cores.pendente} />}
            {completo && <Etiqueta texto="Tudo confirmado" cor={cores.confirmada} />}
          </View>
        </View>
        <Ionicons name="chevron-forward" size={18} color={cores.textoSuave} />
      </Cartao>
    </Pressable>
  );
}
