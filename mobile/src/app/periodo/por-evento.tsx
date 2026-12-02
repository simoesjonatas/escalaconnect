import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import * as SecureStore from 'expo-secure-store';
import { useEffect, useMemo, useState } from 'react';
import { Pressable, View } from 'react-native';

import { useAuth } from '../../lib/auth';
import { mesPorExtenso, periodo } from '../../lib/datas';
import { CaixaDeFiltros, LinhaDeFiltro } from '../../lib/filtros';
import { useEquipes, useEventosElegiveis, useMudarDisponibilidades } from '../../lib/hooks';
import { useTema } from '../../lib/tema';
import { EventoComEquipe } from '../../lib/types';
import { Botao, Cartao, Erro, Estado, Suave, Subtitulo, Tela, Texto } from '../../lib/ui';

type Tipo = 'domingo-manha' | 'domingo-noite' | 'quarta' | 'outros';

const ROTULO_DO_TIPO: Record<Tipo, string> = {
  'domingo-manha': 'Domingo manhã',
  'domingo-noite': 'Domingo noite',
  quarta: 'Quarta',
  outros: 'Outros',
};

/** Tipo do culto pelo dia da semana e horário de início (no fuso do aparelho), não pelo nome. */
function tipoDoEvento(evento: EventoComEquipe): Tipo {
  const inicio = new Date(evento.data_inicio);
  if (inicio.getDay() === 0) return inicio.getHours() < 14 ? 'domingo-manha' : 'domingo-noite';
  if (inicio.getDay() === 3) return 'quarta';
  return 'outros';
}

const DIAS_DA_SEMANA = ['Domingo', 'Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado'];

/** Dia da semana do início do evento (0 = domingo), no fuso do aparelho. */
const diaDoEvento = (evento: EventoComEquipe) => String(new Date(evento.data_inicio).getDay());

const chaveDoMes = (evento: EventoComEquipe) => evento.data_inicio.slice(0, 7);
const chaveDaEquipe = (evento: EventoComEquipe) => (evento.equipe_id ? String(evento.equipe_id) : 'gerais');

/** Opções de um filtro: "todos" mais os valores presentes na lista, na ordem em que aparecem. */
function opcoesDe(
  eventos: EventoComEquipe[],
  chave: (e: EventoComEquipe) => string,
  rotulo: (e: EventoComEquipe) => string,
  rotuloTodos: string,
) {
  const vistas = new Map<string, string>();
  for (const evento of eventos) if (!vistas.has(chave(evento))) vistas.set(chave(evento), rotulo(evento));
  return [{ valor: 'todos', rotulo: rotuloTodos }, ...[...vistas].map(([valor, r]) => ({ valor, rotulo: r }))];
}

/** "Equipe Recepção", sem repetir a palavra quando o nome já começa com "Equipe". */
const nomeDaEquipe = (nome: string) => (/^equipe\b/i.test(nome) ? nome : `Equipe ${nome}`);

const chaveDasEquipes = (usuarioId: number) => `equipes_disponibilidade_${usuarioId}`;

/**
 * Para quais equipes a disponibilidade vale (só quem está em 2+ equipes escolhe). Começa com a
 * escolha da última vez, guardada no aparelho; sem nada guardado, todas.
 */
function useEscolhaDeEquipes() {
  const usuarioId = useAuth().usuario?.id;
  const minhas = useEquipes().data?.aprovadas ?? [];
  const [escolhidas, setEscolhidas] = useState<number[] | null>(null);
  const ids = minhas.map((e) => e.id).join(',');

  useEffect(() => {
    if (!usuarioId || !ids) return;
    const todas = ids.split(',').map(Number);
    SecureStore.getItemAsync(chaveDasEquipes(usuarioId))
      .then((salvo) => {
        const guardadas = (JSON.parse(salvo ?? '[]') as number[]).filter((id) => todas.includes(id));
        setEscolhidas(guardadas.length ? guardadas : todas);
      })
      .catch(() => setEscolhidas(todas));
  }, [usuarioId, ids]);

  function alternar(id: number) {
    const atual = escolhidas ?? [];
    const novas = atual.includes(id) ? atual.filter((e) => e !== id) : [...atual, id];
    setEscolhidas(novas);
    if (usuarioId && novas.length) {
      void SecureStore.setItemAsync(chaveDasEquipes(usuarioId), JSON.stringify(novas)).catch(() => {});
    }
  }

  return { minhas, escolhidas: escolhidas ?? [], alternar, escolhe: minhas.length > 1 };
}

/** Uma opção só não filtra nada. */
function Filtro(props: Parameters<typeof LinhaDeFiltro>[0]) {
  return props.opcoes.length <= 2 ? null : <LinhaDeFiltro {...props} />;
}

export default function PorEvento() {
  const eventos = useEventosElegiveis();
  const mudar = useMudarDisponibilidades();
  const { cores } = useTema();
  const [marcados, setMarcados] = useState<number[]>([]);
  const [mes, setMes] = useState('todos');
  // Vários dias de uma vez (ex.: todo sábado e domingo); vazio = todos os dias.
  const [dias, setDias] = useState<string[]>([]);
  const [tipo, setTipo] = useState('todos');
  const [equipe, setEquipe] = useState('todos');
  const equipes = useEscolhaDeEquipes();
  const semEquipeEscolhida = equipes.escolhe && equipes.escolhidas.length === 0;

  const lista = eventos.data ?? [];
  const filtros = useMemo(() => {
    const ordemDosTipos = Object.keys(ROTULO_DO_TIPO);
    const tipos = opcoesDe(lista, tipoDoEvento, (e) => ROTULO_DO_TIPO[tipoDoEvento(e)], 'Todos os cultos');
    tipos.sort((a, b) =>
      a.valor === 'todos'
        ? -1
        : b.valor === 'todos'
          ? 1
          : ordemDosTipos.indexOf(a.valor) - ordemDosTipos.indexOf(b.valor),
    );
    const presentes = [...new Set(lista.map(diaDoEvento))].sort();
    return {
      meses: opcoesDe(lista, chaveDoMes, (e) => mesPorExtenso(e.data_inicio), 'Todos os meses'),
      dias: [
        { valor: 'todos', rotulo: 'Todos os dias' },
        ...presentes.map((d) => ({ valor: d, rotulo: DIAS_DA_SEMANA[Number(d)] })),
      ],
      tipos,
      equipes: opcoesDe(lista, chaveDaEquipe, (e) => (e.equipe ? nomeDaEquipe(e.equipe) : 'Cultos gerais'), 'Todas'),
    };
  }, [lista]);

  const visiveis = lista.filter(
    (e) =>
      (mes === 'todos' || chaveDoMes(e) === mes) &&
      (dias.length === 0 || dias.includes(diaDoEvento(e))) &&
      (tipo === 'todos' || tipoDoEvento(e) === tipo) &&
      (equipe === 'todos' || chaveDaEquipe(e) === equipe),
  );
  const filtrando = mes !== 'todos' || dias.length > 0 || tipo !== 'todos' || equipe !== 'todos';
  const temFiltros = [filtros.meses, filtros.dias, filtros.tipos, filtros.equipes].some((o) => o.length > 2);
  function limparFiltros() {
    setMes('todos');
    setDias([]);
    setTipo('todos');
    setEquipe('todos');
  }
  const todosVisiveisMarcados = visiveis.length > 0 && visiveis.every((e) => marcados.includes(e.id));

  // Tocar num dia liga/desliga só ele; "Todos os dias" (ou marcar todos) volta a mostrar tudo.
  function alternarDia(dia: string) {
    if (dia === 'todos') return setDias([]);
    const novos = dias.includes(dia) ? dias.filter((d) => d !== dia) : [...dias, dia];
    setDias(novos.length === filtros.dias.length - 1 ? [] : novos);
  }

  const alternar = (id: number) =>
    setMarcados((atual) => (atual.includes(id) ? atual.filter((i) => i !== id) : [...atual, id]));

  // Marcar/desmarcar vale só para o que está visível no filtro; o resto da seleção é mantido.
  function alternarVisiveis() {
    const ids = visiveis.map((e) => e.id);
    setMarcados((atual) =>
      todosVisiveisMarcados ? atual.filter((id) => !ids.includes(id)) : [...new Set([...atual, ...ids])],
    );
  }

  return (
    <Tela aoAtualizar={() => eventos.refetch()}>
      <Texto>Marque os eventos dos próximos 60 dias em que você pode servir.</Texto>
      <Estado consulta={eventos} vazio={eventos.data?.length === 0 && 'Não há eventos novos para marcar.'} />

      {lista.length > 0 && equipes.escolhe && (
        <Cartao style={{ gap: 8 }}>
          <LinhaDeFiltro
            titulo="Para quais equipes?"
            opcoes={equipes.minhas.map((e) => ({ valor: String(e.id), rotulo: e.nome }))}
            ativas={equipes.escolhidas.map(String)}
            aoEscolher={(valor) => equipes.alternar(Number(valor))}
          />
          <Suave style={{ color: semEquipeEscolhida ? cores.perigo : cores.textoSuave }}>
            {semEquipeEscolhida
              ? 'Escolha pelo menos uma equipe.'
              : 'Desmarque as equipes em que você não quer ser escalado nesses eventos.'}
          </Suave>
        </Cartao>
      )}

      {lista.length > 0 && (
        <>
          {temFiltros && (
            <CaixaDeFiltros titulo="Filtrar eventos" filtrando={filtrando} aoLimpar={limparFiltros}>
              <Filtro titulo="Mês" opcoes={filtros.meses} valor={mes} aoEscolher={setMes} />
              <Filtro
                titulo="Dias da semana · pode escolher vários"
                opcoes={filtros.dias}
                ativas={dias.length ? dias : ['todos']}
                aoEscolher={alternarDia}
              />
              <Filtro titulo="Culto" opcoes={filtros.tipos} valor={tipo} aoEscolher={setTipo} />
              <Filtro titulo="Equipe" opcoes={filtros.equipes} valor={equipe} aoEscolher={setEquipe} />
            </CaixaDeFiltros>
          )}

          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
            <Suave>
              {filtrando ? `Mostrando ${visiveis.length} de ${lista.length}` : `${lista.length} eventos`} ·{' '}
              {marcados.length} selecionado{marcados.length === 1 ? '' : 's'}
            </Suave>
            {visiveis.length > 0 && (
              <Pressable onPress={alternarVisiveis} hitSlop={8} accessibilityRole="button">
                <Suave style={{ color: cores.primaria, fontWeight: '600' }}>
                  {todosVisiveisMarcados ? 'Desmarcar todos' : 'Marcar todos'}
                </Suave>
              </Pressable>
            )}
          </View>
        </>
      )}

      {lista.length > 0 && visiveis.length === 0 && (
        <Suave style={{ textAlign: 'center', marginTop: 16 }}>Nenhum evento com esses filtros.</Suave>
      )}

      {visiveis.map((evento) => {
        const marcado = marcados.includes(evento.id);
        return (
          <Pressable
            key={evento.id}
            onPress={() => alternar(evento.id)}
            accessibilityRole="checkbox"
            accessibilityState={{ checked: marcado }}>
            <Cartao style={marcado ? { borderColor: cores.primaria } : undefined}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
                <Ionicons
                  name={marcado ? 'checkbox' : 'square-outline'}
                  size={26}
                  color={marcado ? cores.primaria : cores.textoSuave}
                />
                <View style={{ flex: 1, gap: 2 }}>
                  <Subtitulo>{evento.nome}</Subtitulo>
                  <Suave>{periodo(evento.data_inicio, evento.data_fim)}</Suave>
                  {!!evento.equipe && <Suave>{nomeDaEquipe(evento.equipe)}</Suave>}
                </View>
              </View>
            </Cartao>
          </Pressable>
        );
      })}

      <Erro erro={mudar.error} />
      {lista.length > 0 && (
        <Botao
          titulo={marcados.length ? `Salvar (${marcados.length})` : 'Salvar'}
          desabilitado={marcados.length === 0 || semEquipeEscolhida}
          carregando={mudar.isPending}
          aoTocar={() =>
            mudar.mutate(
              {
                acao: 'por-evento',
                evento_ids: marcados,
                ...(equipes.escolhe && { equipe_ids: equipes.escolhidas }),
              },
              { onSuccess: () => router.back() },
            )
          }
        />
      )}
    </Tela>
  );
}
