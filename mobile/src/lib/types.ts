// Formatos devolvidos pela API (/api/v1/). Ver api/serializers/ no backend.

export type Usuario = {
  id: number;
  username: string;
  first_name: string;
  last_name: string;
  nome_completo: string;
  email: string;
  telefone: string | null;
  aniversario: string | null;
  precisa_definir_senha: boolean;
  precisa_aceitar_termo: boolean;
  em_equipe: boolean;
  lider: boolean;
};

export type Evento = {
  id: number;
  nome: string;
  data_inicio: string;
  data_fim: string;
  observacao: string | null;
};

/** Evento com a equipe dona dele (null = culto geral, aberto a todos). */
export type EventoComEquipe = Evento & {
  equipe_id: number | null;
  equipe: string | null;
};

export type EventoCalendario = EventoComEquipe & {
  escalado: boolean;
  confirmada: boolean;
  funcoes: string[];
};

export type Escala = {
  id: number;
  evento: Evento;
  funcao: string;
  equipe: string;
  equipe_id: number;
  confirmada: boolean;
  data_confirmacao: string | null;
  tem_impedimento: boolean;
  troca_pendente: boolean;
};

export type Home = {
  tem_disponibilidade: boolean;
  tem_escalas: boolean;
  escalas_pendentes: number;
  falta_email: boolean;
  falta_telefone: boolean;
  proxima_escala: Escala | null;
  /** Membro aprovado de alguma equipe (sem isso não pode informar disponibilidade). */
  em_equipe?: boolean;
  /** Vagas da equipe em que o voluntário ainda pode se oferecer. */
  vagas_abertas?: number;
  /** Avisos ainda não lidos na caixa do app (o sino do Início). */
  avisos_nao_lidos?: number;
  /** Impedimentos, trocas e candidaturas esperando o líder (0 para quem não lidera). */
  pendencias_lider?: number;
  /** Novidades ainda não vistas e a mais nova delas (cartão "O que há de novo"). */
  novidades_nao_vistas?: number;
  novidade?: { id: number; titulo: string; data: string } | null;
};

/** O que mudou no app e no site (Perfil → Novidades). */
export type Novidade = {
  id: number;
  titulo: string;
  texto: string;
  data: string;
  so_lideres: boolean;
  /** Ainda não vista. */
  nova: boolean;
};

export type Novidades = { novidades: Novidade[]; nao_vistas: number };

export type Disponibilidade = {
  id: number;
  data_inicio: string;
  data_fim: string;
  evento_id: number | null;
  evento: string | null;
  /** Para quais equipes vale; vazio (ou servidor anterior) = todas. */
  equipes?: Equipe[];
};

export type Equipe = { id: number; nome: string };

export type Equipes = { aprovadas: Equipe[]; pendentes: Equipe[]; disponiveis: Equipe[] };

/** Links do .ics das escalas (sem login; trocar a senha invalida). */
export type Agenda = { https: string; webcal: string };

/** Outra função da mesma equipe no mesmo culto; `nome` nulo = vaga sem ninguém. */
export type Colega = { funcao: string; nome: string | null; confirmada: boolean };

/** GET /eventos/{id}/escala/: quem está (ou esteve) escalado, por equipe. */
export type EscalaDoEvento = {
  evento: EventoComEquipe;
  passado: boolean;
  /** Admin, ou líder da equipe do evento: pode editar e excluir (servidor anterior não manda). */
  pode_editar?: boolean;
  equipes: { equipe: string; pessoas: (Colega & { eu: boolean })[] }[];
};

export type Historico = {
  mes: number;
  ano: number;
  total: number;
  desde: string | null;
  por_funcao: { funcao: string; equipe: string; total: number }[];
  ultimas: Escala[];
};

// ── Painel do líder (/lider/) ──

export type Pessoa = { id: number; nome: string };

export type EscalaDaEquipe = Pick<Escala, 'id' | 'evento' | 'funcao' | 'equipe' | 'equipe_id' | 'confirmada'>;

export type Impedimento = {
  id: number;
  motivo: string;
  data_solicitacao: string;
  pessoa: Pessoa;
  escala: EscalaDaEquipe;
};

export type Troca = { id: number; data_solicitacao: string; pessoa: Pessoa; escala: EscalaDaEquipe };

export type Candidatura = { id: number; pessoa: Pessoa; equipe: string; equipe_id: number };

/** Voluntário que se ofereceu para uma vaga em aberto. */
/** `ja_escalado_em`: outra função em que a pessoa já serve neste evento (ex.: "Revisor · COPY"). */
export type Oferta = {
  id: number;
  data_candidatura: string;
  pessoa: Pessoa;
  escala: EscalaDaEquipe;
  ja_escalado_em?: string | null;
};

export type PendenciasDoLider = {
  impedimentos: Impedimento[];
  trocas: Troca[];
  ofertas: Oferta[];
  candidaturas: Candidatura[];
};

/** `ofertas`: quantos se ofereceram e esperam o líder (ausente em servidor antigo). */
export type Vaga = EscalaDaEquipe & {
  disponiveis: number;
  ofertas?: number;
  /** Primeiro nome de quem se ofereceu, por ordem de chegada (servidor anterior não manda). */
  quem_ofereceu?: string[];
};

export type Candidato = Pessoa & {
  disponivel: boolean;
  se_ofereceu: boolean;
  servicos_no_mes: number;
  /** Outra função em que já serve neste evento; o líder pode escalar mesmo assim, confirmando. */
  ja_escalado_em?: string | null;
  /** Tem dias para escolher (marcou disponibilidade ou se ofereceu); servidor anterior não manda. */
  tem_dias?: boolean;
};

/** Impedimento ou troca à espera na escala: o líder vê quem pode substituir antes de aprovar. */
export type PedidoNaEscala = { tipo: 'impedimentos' | 'trocas'; id: number; pessoa: Pessoa; motivo: string | null };

/**
 * `pessoa`: quem está na escala (nula na vaga em aberto). `confirmada`: a pessoa já confirmou; aí o
 * líder não troca direto, só tira da escala (a vaga fica aberta) ou exclui a função.
 */
export type DetalheDaVaga = {
  vaga: Vaga;
  pedido?: PedidoNaEscala | null;
  pessoa?: Pessoa | null;
  confirmada?: boolean;
  candidatos: Candidato[];
};

/** Vaga da equipe do voluntário (tela "Vagas em aberto"). */
export type VagaAberta = EscalaDaEquipe & { me_ofereci: boolean };

export type ContagemDoCulto = { total: number; confirmadas: number; pendentes: number; vagas: number };

/** Culto com as contagens das equipes lideradas (somadas e, em `por_equipe`, separadas). */
export type Culto = EventoComEquipe &
  ContagemDoCulto & { por_equipe: (ContagemDoCulto & { equipe_id: number; equipe: string })[] };

export type EscalaDoCulto = {
  id: number;
  funcao: string;
  equipe: string;
  pessoa: Pessoa | null;
  confirmada: boolean;
  tem_impedimento: boolean;
  troca_pendente: boolean;
  /** Só nas vagas: quem se ofereceu e quantos marcaram disponibilidade (ausentes em servidor antigo).
   * `ja_escalado_em`: outra função em que a pessoa já serve neste evento. */
  ofertas?: (Pessoa & { ja_escalado_em?: string | null })[];
  disponiveis?: number | null;
};

export type DetalheDoCulto = { evento: EventoComEquipe; pode_editar?: boolean; escalas: EscalaDoCulto[] };

/** O evento para editar, com o que vai junto se for excluído. */
export type EventoParaEditar = EventoComEquipe & { funcoes: number; escalados: number };

/** No mês e na equipe: datas marcadas, vagas em que quer servir e escalas. */
export type RespostaDoMes = Pessoa & { marcados: number; ofertas?: number; escalas?: number };

export type DisponibilidadeDaEquipe = {
  equipes: Equipe[];
  equipe_id: number | null;
  ano: number | null;
  mes: number | null;
  faltantes: Pessoa[];
  /** Quem marcou no mês e quantas datas (servidor anterior não manda). */
  marcaram?: RespostaDoMes[];
  /** Sem disponibilidade para a equipe, mas se ofereceram em vagas dela no mês. */
  querem_servir?: RespostaDoMes[];
  /** Só estão escalados na equipe no mês: não recebem o pedido. */
  escalados?: RespostaDoMes[];
  /** Marcaram no mês só para outras equipes: não faltam e não recebem o pedido. */
  so_outras_equipes?: Pessoa[];
  membros: number;
};

/** Vaga aberta num dia que a pessoa escolheu; `se_ofereceu` se ela pediu essa vaga. */
export type VagaDaPessoa = {
  id: number;
  funcao: string;
  equipe: string;
  equipe_id: number;
  se_ofereceu: boolean;
  /** Quantos outros (fora a pessoa) se ofereceram ou estão disponíveis para a vaga. */
  outros_querem: number;
  outros_disponiveis: number;
};

/** Um dia que a pessoa escolheu: marcou disponibilidade, se ofereceu ou já está escalada. */
export type EscolhaDaPessoa = {
  evento: Escala['evento'];
  /** As equipes do líder têm função no culto: dá para abrir a tela dele. */
  culto_da_equipe: boolean;
  disponivel: boolean;
  ja_escalado_em: string | null;
  vagas: VagaDaPessoa[];
};

export type EscolhasDaPessoa = {
  pessoa: Pessoa;
  equipes: string[];
  servicos_no_mes: number;
  eventos: EscolhaDaPessoa[];
};

/** Notificação guardada na caixa de avisos. `tipo` e `escala_id` são os mesmos do push. */
export type Aviso = {
  id: number;
  titulo: string;
  corpo: string;
  tipo: string;
  escala_id: number | null;
  /** Culto da escala (avisos de oferta abrem a tela do culto). Ausente em servidor antigo. */
  evento_id?: number | null;
  /** Aviso de um comunicado: tocar abre o texto inteiro. Ausente em servidor antigo. */
  comunicado_id?: number | null;
  criado_em: string;
  lido: boolean;
};

export type CaixaDeAvisos = { nao_lidos: number; avisos: Aviso[] };

// ── Ferramentas do líder: criar evento, gerar em massa, funções em eventos e PDF ──

export type FuncaoDaEquipe = { id: number; nome: string };

/** Equipes que o líder lidera (com as funções) e os meses do "gerar em massa" (atual e próximo). */
export type OpcoesDeEventos = {
  admin: boolean;
  equipes: (Equipe & { funcoes: FuncaoDaEquipe[] })[];
  meses: { valor: string; rotulo: string }[];
};

/** Evento futuro onde o líder pode pôr funções; `funcao_ids` = funções das equipes dele já presentes. */
export type EventoEditavel = EventoComEquipe & { funcao_ids: number[] };

export type NovoEvento = {
  nome: string;
  /** Nulo = evento público (só admin). */
  equipe_id: number | null;
  data_inicio: string;
  data_fim: string;
  observacao: string;
  funcao_ids: number[];
};

export type EventosEmMassa = {
  nome: string;
  equipe_id: number;
  meses: string[];
  /** 0 = segunda ... 6 = domingo, como no site. */
  dias_da_semana: number[];
  horario_inicio: string;
  horario_fim: string;
  observacao: string;
  funcao_ids: number[];
};

export type PedidoDePdf = { equipe_id: number; ano: number; mes: number; estilo: 'connect' | 'escuro' | 'mural' };

// ── Gestão da equipe pelo líder ──

export type EquipeDoLider = {
  id: number;
  nome: string;
  /** Só o admin troca o nome da equipe (como no site). */
  pode_renomear: boolean;
  /** `escalas`: quantas escalas usam a função; com alguma, não dá para excluir pelo app. */
  funcoes: { id: number; nome: string; escalas: number }[];
  lideres: { id: number; pessoa: Pessoa; sou_eu: boolean }[];
  /** `sem_app`: sem aparelho com as notificações do app; `tem_email`: os pedidos chegam por e-mail. */
  integrantes: {
    id: number;
    pessoa: Pessoa;
    lider: boolean;
    escalas_futuras: number;
    sem_app?: boolean;
    tem_email?: boolean;
  }[];
  pendentes: { id: number; pessoa: Pessoa }[];
};

export type Turno = 'manha' | 'tarde' | 'noite';

/** Uma linha da escala fixa: em qual culto (dia + turno + semana do mês), quem e em qual função. */
export type LinhaDaEscalaFixa = {
  id: number;
  /** 0 = segunda … 6 = domingo. */
  dia_semana: number;
  turno: Turno;
  /** 0 = toda semana; 1 a 5 = 1º a 5º daquele dia no mês. */
  semana: number;
  /** "Domingo de manhã". */
  culto: string;
  /** "Todo domingo", "3º domingo do mês". */
  quando: string;
  funcao: { id: number; nome: string };
  usuario: Pessoa;
};

export type EscalaFixa = {
  equipe: { id: number; nome: string };
  ativa: boolean;
  itens: LinhaDaEscalaFixa[];
  funcoes: { id: number; nome: string }[];
  membros: Pessoa[];
};

/** O que mudou nos cultos depois de salvar a escala fixa. */
export type ResultadoDaEscalaFixa = {
  resumo: string;
  preenchidas: number;
  liberadas: number;
  puladas: { evento: string; data: string; funcao: string; pessoa: string; motivo: string }[];
  nao_alteradas: { evento: string; data: string; funcao: string; pessoa: string; motivo: string }[];
};

/** Uma conversa do chat do culto: a do culto inteiro (`equipe` vazio) ou a de uma equipe. */
export type ConversaDoChat = {
  equipe: { id: number; nome: string } | null;
  titulo: string;
  nao_lidas: number;
  silenciada: boolean;
};

/** As conversas que a pessoa vê num culto. Fecha (só leitura) quando o culto termina e some em `apaga_em`. */
export type ChatDoCulto = {
  evento: EventoComEquipe;
  aberta: boolean;
  /** O admin bloqueou: todas as conversas do culto ficam só para leitura. */
  bloqueado?: boolean;
  pode_bloquear?: boolean;
  apaga_em: string;
  conversas: ConversaDoChat[];
};

/** `rotulo`: equipe de quem escreveu (conversa do culto) ou função (conversa da equipe). `mencoes`: marcados com @. */
export type MensagemDoChat = {
  id: number;
  texto: string;
  criada_em: string;
  autor: Pessoa;
  rotulo: string;
  mencoes: Pessoa[];
  /** A mensagem respondida (vazia se não é resposta ou se a original foi apagada). */
  resposta_a: { id: number; texto: string; autor: Pessoa } | null;
  minha: boolean;
  pode_apagar: boolean;
};

/** `pessoas`: quem dá para marcar com @ (os participantes da conversa, menos você). */
export type MensagensDoChat = {
  aberta: boolean;
  bloqueado?: boolean;
  silenciada: boolean;
  mensagens: MensagemDoChat[];
  pessoas: (Pessoa & { rotulo: string })[];
};

/** Para onde o líder (equipes que lidera) ou o admin (todos, só líderes) pode mandar um comunicado. */
export type DestinoDoComunicado = {
  para: 'equipe' | 'todos' | 'lideres';
  equipe_id: number | null;
  rotulo: string;
  pessoas: number;
  no_app: number;
  por_email: number;
};

export type DestinosDoComunicado = { destinos: DestinoDoComunicado[]; tamanho_maximo: number };

export type NovoComunicado = {
  para: DestinoDoComunicado['para'];
  equipe_id: number | null;
  titulo: string;
  texto: string;
};

export type Comunicado = {
  id: number;
  titulo: string;
  texto: string;
  /** "Equipe Som", "Todos do app" ou "Só líderes". */
  para: string;
  /** "Ana Souza · líder da equipe Som" ou "Ana Souza · administração". */
  remetente: string;
  criado_em: string;
  /** Só para quem mandou: quantos receberam, abriram no app e foram por e-mail. */
  meu?: boolean;
  pessoas?: number;
  lidos?: number;
  por_email?: number;
};
