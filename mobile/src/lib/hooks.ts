import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from './api';
import {
  Agenda,
  CaixaDeAvisos,
  Colega,
  EscalaDoEvento,
  Culto,
  DetalheDaVaga,
  DetalheDoCulto,
  DisponibilidadeDaEquipe,
  EquipeDoLider,
  EscalaFixa,
  EscolhasDaPessoa,
  ResultadoDaEscalaFixa,
  Disponibilidade,
  Equipes,
  Escala,
  EventoCalendario,
  EventoComEquipe,
  EventoEditavel,
  EventosEmMassa,
  Historico,
  Home,
  Novidades,
  NovoEvento,
  OpcoesDeEventos,
  PedidoDePdf,
  PendenciasDoLider,
  Pessoa,
  Vaga,
  VagaAberta,
} from './types';

export const useHome = () => useQuery({ queryKey: ['home'], queryFn: () => api<Home>('GET', '/home/') });

export const useEscalas = () => useQuery({ queryKey: ['escalas'], queryFn: () => api<Escala[]>('GET', '/escalas/') });

export const useEscala = (id: number) =>
  useQuery({ queryKey: ['escalas', id], queryFn: () => api<Escala>('GET', `/escalas/${id}/`) });

export type AcaoDeEscala =
  | { tipo: 'confirmar' }
  | { tipo: 'impedimento'; motivo: string }
  | { tipo: 'pedir-troca' }
  | { tipo: 'cancelar-impedimento' }
  | { tipo: 'cancelar-troca' };

/** Confirmar, sinalizar ou cancelar impedimento, pedir ou cancelar troca: todas devolvem a escala atualizada. */
export function useAcaoDeEscala(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (acao: AcaoDeEscala) => {
      switch (acao.tipo) {
        case 'confirmar':
          return api<Escala>('POST', `/escalas/${id}/confirmar/`);
        case 'impedimento':
          return api<Escala>('POST', `/escalas/${id}/impedimento/`, { motivo: acao.motivo });
        case 'cancelar-impedimento':
          return api<Escala>('DELETE', `/escalas/${id}/impedimento/`);
        case 'pedir-troca':
          return api<Escala>('POST', `/escalas/${id}/troca/`);
        case 'cancelar-troca':
          return api<Escala>('DELETE', `/escalas/${id}/troca/`);
      }
    },
    onSuccess: (escala) => {
      queryClient.setQueryData(['escalas', id], escala);
      // Lista, início e calendário mostram o estado da escala.
      for (const chave of ['escalas', 'home', 'eventos']) void queryClient.invalidateQueries({ queryKey: [chave] });
    },
  });
}

export const useEventos = (inicio: string, fim: string) =>
  useQuery({
    queryKey: ['eventos', inicio, fim],
    queryFn: () => api<EventoCalendario[]>('GET', `/eventos/?inicio=${inicio}&fim=${fim}`),
  });

export const useDisponibilidades = () =>
  useQuery({ queryKey: ['disponibilidades'], queryFn: () => api<Disponibilidade[]>('GET', '/disponibilidades/') });

/** Eventos dos próximos 60 dias em que o voluntário ainda não marcou disponibilidade. */
export const useEventosElegiveis = () =>
  useQuery({
    queryKey: ['disponibilidades', 'eventos'],
    queryFn: () => api<EventoComEquipe[]>('GET', '/disponibilidades/eventos/'),
  });

export type MudancaDeDisponibilidade =
  { acao: 'por-evento'; evento_ids: number[]; equipe_ids?: number[] } | { acao: 'excluir'; id: number };

export function useMudarDisponibilidades() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (mudanca: MudancaDeDisponibilidade) =>
      mudanca.acao === 'por-evento'
        ? api('POST', '/disponibilidades/por-evento/', {
            evento_ids: mudanca.evento_ids,
            equipe_ids: mudanca.equipe_ids,
          })
        : api('DELETE', `/disponibilidades/${mudanca.id}/`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['disponibilidades'] });
      void queryClient.invalidateQueries({ queryKey: ['home'] });
    },
  });
}

export const useEquipes = () => useQuery({ queryKey: ['equipes'], queryFn: () => api<Equipes>('GET', '/equipes/') });

export function useCandidatura() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ equipeId, cancelar }: { equipeId: number; cancelar?: boolean }) =>
      api<Equipes>(cancelar ? 'DELETE' : 'POST', `/equipes/${equipeId}/candidatura/`),
    onSuccess: (equipes) => {
      queryClient.setQueryData(['equipes'], equipes);
      void queryClient.invalidateQueries({ queryKey: ['home'] });
    },
  });
}

export const useAgenda = () =>
  useQuery({ queryKey: ['agenda'], queryFn: () => api<Agenda>('GET', '/me/agenda/'), staleTime: Infinity });

export const useColegas = (id: number) =>
  useQuery({ queryKey: ['escalas', id, 'equipe'], queryFn: () => api<Colega[]>('GET', `/escalas/${id}/equipe/`) });

export const useEscalaDoEvento = (id: number) =>
  useQuery({
    queryKey: ['eventos', id, 'escala'],
    queryFn: () => api<EscalaDoEvento>('GET', `/eventos/${id}/escala/`),
  });

export const useHistorico = () =>
  useQuery({ queryKey: ['historico'], queryFn: () => api<Historico>('GET', '/me/historico/') });

// ── Painel do líder ──

export const usePendenciasDoLider = () =>
  useQuery({ queryKey: ['lider', 'pendencias'], queryFn: () => api<PendenciasDoLider>('GET', '/lider/pendencias/') });

/** `ativo` false: não busca (ex.: o Calendário de quem não é líder). */
export const useVagas = (ativo = true) =>
  useQuery({ queryKey: ['lider', 'vagas'], queryFn: () => api<Vaga[]>('GET', '/lider/vagas/'), enabled: ativo });

export const useVaga = (id: number) =>
  useQuery({ queryKey: ['lider', 'vagas', id], queryFn: () => api<DetalheDaVaga>('GET', `/lider/vagas/${id}/`) });

export type AcaoDoLider = {
  tipo: 'impedimentos' | 'trocas' | 'ofertas' | 'candidaturas';
  id: number;
  acao: 'aprovar' | 'recusar';
  /** Oferta de quem já serve em outra função do evento: o líder confirmou que quer escalar. */
  mesmo_evento?: boolean;
};

function useAtualizarPainel() {
  const queryClient = useQueryClient();
  // Painel, contador da aba e as telas do voluntário que mostram as mesmas escalas.
  return () => {
    for (const chave of ['lider', 'home', 'escalas', 'eventos', 'vagas']) {
      void queryClient.invalidateQueries({ queryKey: [chave] });
    }
  };
}

/** Aprovar/recusar uma pendência. Aprovar impedimento ou troca devolve a vaga liberada. */
export function useAcaoDoLider() {
  const atualizar = useAtualizarPainel();
  return useMutation({
    mutationFn: ({ tipo, id, acao, mesmo_evento }: AcaoDoLider) =>
      api<{ vaga_id: number } | undefined>(
        'POST',
        `/lider/${tipo}/${id}/${acao}/`,
        mesmo_evento ? { mesmo_evento } : undefined,
      ),
    // Também no erro: a ação pode ter sido salva (ex.: falha depois do commit) e a tela deve mostrar o real.
    onSettled: atualizar,
  });
}

export const useEscolhasDaPessoa = (id: number) =>
  useQuery({
    queryKey: ['lider', 'pessoa', id],
    queryFn: () => api<EscolhasDaPessoa>('GET', `/lider/pessoas/${id}/escolhas/`),
  });

/** Escalar alguém numa vaga escolhida na hora (tela dos dias da pessoa). */
export function useEscalar() {
  const atualizar = useAtualizarPainel();
  return useMutation({
    mutationFn: ({ vagaId, usuarioId, mesmoEvento }: { vagaId: number; usuarioId: number; mesmoEvento?: boolean }) =>
      api('POST', `/lider/vagas/${vagaId}/escalar/`, { usuario_id: usuarioId, mesmo_evento: !!mesmoEvento }),
    onSettled: atualizar,
  });
}

export function useEscalarNaVaga(vagaId: number) {
  const atualizar = useAtualizarPainel();
  return useMutation({
    mutationFn: ({ usuarioId, mesmoEvento }: { usuarioId: number; mesmoEvento?: boolean }) =>
      api('POST', `/lider/vagas/${vagaId}/escalar/`, { usuario_id: usuarioId, mesmo_evento: !!mesmoEvento }),
    onSettled: atualizar,
  });
}

export const useCultos = (ativo = true) =>
  useQuery({ queryKey: ['lider', 'cultos'], queryFn: () => api<Culto[]>('GET', '/lider/cultos/'), enabled: ativo });

export const useCulto = (id: number) =>
  useQuery({ queryKey: ['lider', 'cultos', id], queryFn: () => api<DetalheDoCulto>('GET', `/lider/cultos/${id}/`) });

export type CanalDoPedido = 'app' | 'todos';

/** Pede a confirmação (só app, ou e-mail e app) de quem ainda não confirmou no culto; devolve quantos eram. */
export function usePedirConfirmacao(eventoId: number) {
  return useMutation({
    mutationFn: (canal: CanalDoPedido) =>
      api<{ pendentes: number }>('POST', `/lider/cultos/${eventoId}/pedir-confirmacao/`, { canal }),
  });
}

export type FiltroDeDisponibilidade = { equipe?: number; ano?: number; mes?: number };

export const useDisponibilidadeDaEquipe = ({ equipe, ano, mes }: FiltroDeDisponibilidade) =>
  useQuery({
    queryKey: ['lider', 'disponibilidade', equipe, ano, mes],
    queryFn: () => {
      const params = Object.entries({ equipe, ano, mes })
        .filter(([, valor]) => valor !== undefined)
        .map(([chave, valor]) => `${chave}=${valor}`)
        .join('&');
      return api<DisponibilidadeDaEquipe>('GET', `/lider/disponibilidade/${params ? `?${params}` : ''}`);
    },
  });

export type PedidoDeDisponibilidade = { equipe_id: number; ano: number; mes: number; canal: CanalDoPedido };

export const usePedirDisponibilidade = () =>
  useMutation({
    mutationFn: (pedido: PedidoDeDisponibilidade) =>
      api<{ faltantes: number }>('POST', '/lider/disponibilidade/pedir/', pedido),
  });

// ── Vagas em aberto (voluntário) ──

export const useVagasAbertas = () =>
  useQuery({ queryKey: ['vagas'], queryFn: () => api<VagaAberta[]>('GET', '/vagas/') });

/** Oferecer-se para uma vaga (ou desistir da oferta). */
export function useOferta() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ vagaId, desistir }: { vagaId: number; desistir?: boolean }) =>
      api<VagaAberta | null>(desistir ? 'DELETE' : 'POST', `/vagas/${vagaId}/oferta/`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['vagas'] });
      void queryClient.invalidateQueries({ queryKey: ['home'] });
      // Quem também lidera a equipe vê a oferta no painel e na prévia do Calendário.
      void queryClient.invalidateQueries({ queryKey: ['lider'] });
    },
  });
}

// ── Caixa de avisos ──

export const useAvisos = () => useQuery({ queryKey: ['avisos'], queryFn: () => api<CaixaDeAvisos>('GET', '/avisos/') });

/** Marca todos os avisos como lidos; atualiza o sino (contador da /home/). */
export function useMarcarAvisosLidos() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api<{ nao_lidos: number }>('POST', '/avisos/ler/'),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['home'] }),
  });
}

// ── Novidades ──

export const useNovidades = () =>
  useQuery({ queryKey: ['novidades'], queryFn: () => api<Novidades>('GET', '/novidades/') });

/** Tudo o que existe passa a contar como visto: some o cartão do Início e a marca do Perfil. */
export function useMarcarNovidadesVistas() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api<{ nao_vistas: number }>('POST', '/novidades/vistas/'),
    onSuccess: () => {
      queryClient.setQueryData<Home>(['home'], (home) => home && { ...home, novidades_nao_vistas: 0, novidade: null });
      void queryClient.invalidateQueries({ queryKey: ['home'] });
    },
  });
}

// ── Ferramentas do líder ──

export const useOpcoesDeEventos = () =>
  useQuery({
    queryKey: ['lider', 'eventos', 'opcoes'],
    queryFn: () => api<OpcoesDeEventos>('GET', '/lider/eventos/opcoes/'),
  });

export const useEventosEditaveis = () =>
  useQuery({ queryKey: ['lider', 'eventos'], queryFn: () => api<EventoEditavel[]>('GET', '/lider/eventos/') });

/** Criar evento, gerar em massa e pôr funções mudam cultos, vagas e calendário. */
function useAtualizarEventos() {
  const queryClient = useQueryClient();
  return () => {
    for (const chave of ['lider', 'eventos', 'vagas', 'home'])
      void queryClient.invalidateQueries({ queryKey: [chave] });
  };
}

export function useCriarEvento() {
  const atualizar = useAtualizarEventos();
  return useMutation({
    mutationFn: (evento: NovoEvento) => api<EventoComEquipe & { vagas: number }>('POST', '/lider/eventos/', evento),
    onSuccess: atualizar,
  });
}

export function useGerarEventosEmMassa() {
  const atualizar = useAtualizarEventos();
  return useMutation({
    mutationFn: (pedido: EventosEmMassa) =>
      api<{ criados: number; ignorados: number; vagas_por_evento: number }>('POST', '/lider/eventos/em-massa/', pedido),
    onSuccess: atualizar,
  });
}

export function useAplicarFuncoes() {
  const atualizar = useAtualizarEventos();
  return useMutation({
    mutationFn: (pedido: { evento_ids: number[]; funcao_ids: number[] }) =>
      api<{ criadas: number; existentes: number }>('POST', '/lider/eventos/funcoes/', pedido),
    onSuccess: atualizar,
  });
}

/** Link temporário do PDF (o mesmo do site), para abrir no navegador do celular. */
export const useLinkDoPdf = () =>
  useMutation({ mutationFn: (pedido: PedidoDePdf) => api<{ url: string }>('POST', '/lider/pdf/', pedido) });

// ── Gestão da equipe ──

export const useEquipeDoLider = (id: number | undefined) =>
  useQuery({
    queryKey: ['lider', 'equipe', id],
    queryFn: () => api<EquipeDoLider>('GET', `/lider/equipes/${id}/`),
    enabled: !!id,
  });

/** Busca quem pode entrar na equipe (a partir de 2 letras). */
export const useBuscaDeIntegrantes = (equipeId: number, termo: string) =>
  useQuery({
    queryKey: ['lider', 'equipe', equipeId, 'busca', termo],
    queryFn: () => api<Pessoa[]>('GET', `/lider/equipes/${equipeId}/integrantes/?q=${encodeURIComponent(termo)}`),
    enabled: termo.trim().length >= 2,
  });

export type MudancaNaEquipe =
  | { tipo: 'renomear-equipe'; equipeId: number; nome: string }
  | { tipo: 'criar-funcao'; equipeId: number; nome: string }
  | { tipo: 'renomear-funcao'; id: number; nome: string }
  | { tipo: 'excluir-funcao'; id: number }
  | { tipo: 'remover-lider'; id: number }
  | { tipo: 'adicionar-integrante'; equipeId: number; usuarioId: number }
  | { tipo: 'remover-integrante'; id: number };

/** Funções, lideranças e integrantes; tudo recarrega a equipe, o painel e as opções de eventos. */
export function useMudarEquipe() {
  const atualizar = useAtualizarEventos();
  return useMutation({
    mutationFn: (m: MudancaNaEquipe) => {
      switch (m.tipo) {
        case 'renomear-equipe':
          return api('PATCH', `/lider/equipes/${m.equipeId}/`, { nome: m.nome });
        case 'criar-funcao':
          return api('POST', `/lider/equipes/${m.equipeId}/funcoes/`, { nome: m.nome });
        case 'renomear-funcao':
          return api('PATCH', `/lider/funcoes/${m.id}/`, { nome: m.nome });
        case 'excluir-funcao':
          return api('DELETE', `/lider/funcoes/${m.id}/`);
        case 'remover-lider':
          return api('DELETE', `/lider/liderancas/${m.id}/`);
        case 'adicionar-integrante':
          return api('POST', `/lider/equipes/${m.equipeId}/integrantes/`, { usuario_id: m.usuarioId });
        case 'remover-integrante':
          return api('DELETE', `/lider/integrantes/${m.id}/`);
      }
    },
    onSettled: atualizar,
  });
}

// ── Escala fixa ──

export const useEscalaFixa = (equipeId: number | undefined) =>
  useQuery({
    queryKey: ['lider', 'escala-fixa', equipeId],
    queryFn: () => api<EscalaFixa>('GET', `/lider/equipes/${equipeId}/escala-fixa/`),
    enabled: !!equipeId,
  });

export type DadosDaLinha = { dia_semana: number; turno: string; semana: number; funcao_id: number; usuario_id: number };

export type MudancaNaEscalaFixa =
  | { tipo: 'ligar'; equipeId: number; ativa: boolean }
  | { tipo: 'adicionar'; equipeId: number; linha: DadosDaLinha }
  | { tipo: 'editar'; id: number; linha: DadosDaLinha }
  | { tipo: 'excluir'; id: number };

/** Mexer na escala fixa preenche (ou libera) cultos: recarrega tudo do líder e as escalas. */
export function useMudarEscalaFixa() {
  const atualizar = useAtualizarEventos();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (m: MudancaNaEscalaFixa) => {
      switch (m.tipo) {
        case 'ligar':
          return api<ResultadoDaEscalaFixa>('PATCH', `/lider/equipes/${m.equipeId}/escala-fixa/`, { ativa: m.ativa });
        case 'adicionar':
          return api<ResultadoDaEscalaFixa>('POST', `/lider/equipes/${m.equipeId}/escala-fixa/itens/`, m.linha);
        case 'editar':
          return api<ResultadoDaEscalaFixa>('PATCH', `/lider/escala-fixa/itens/${m.id}/`, m.linha);
        case 'excluir':
          return api<ResultadoDaEscalaFixa>('DELETE', `/lider/escala-fixa/itens/${m.id}/`);
      }
    },
    onSettled: () => {
      atualizar();
      void queryClient.invalidateQueries({ queryKey: ['escalas'] });
    },
  });
}
