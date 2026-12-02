import Ionicons from '@expo/vector-icons/Ionicons';
import { addMonths } from 'date-fns';
import { router } from 'expo-router';
import { useState } from 'react';
import { Alert, Pressable, View } from 'react-native';

import { mesPorExtenso } from '../../lib/datas';
import { LinhaDeFiltro } from '../../lib/filtros';
import { PedidoDeDisponibilidade, useDisponibilidadeDaEquipe, usePedirDisponibilidade } from '../../lib/hooks';
import { useTema } from '../../lib/tema';
import { RespostaDoMes } from '../../lib/types';
import { Avatar, Botao, Cartao, Erro, Estado, Rotulo, Suave, Subtitulo, Tela, Texto } from '../../lib/ui';

/** Este mês e os dois seguintes, no formato da API (ano e mês 1–12). */
const MESES = [0, 1, 2].map((n) => {
  const data = addMonths(new Date(), n);
  return { valor: `${data.getFullYear()}-${data.getMonth() + 1}`, rotulo: mesPorExtenso(data) };
});

/** Quantos já marcaram, em barra. */
function Progresso({ feito, total }: { feito: number; total: number }) {
  const { cores } = useTema();
  const fracao = total ? feito / total : 1;
  return (
    <View style={{ height: 8, borderRadius: 4, backgroundColor: cores.borda, overflow: 'hidden' }}>
      <View style={{ width: `${fracao * 100}%`, height: '100%', backgroundColor: cores.primaria }} />
    </View>
  );
}

function Pessoa({
  nome,
  detalhe,
  querServir,
  aoTocar,
}: {
  nome: string;
  detalhe?: string;
  /** Se ofereceu para vaga da equipe: mostra a mãozinha ao lado do nome. */
  querServir?: boolean;
  aoTocar?: () => void;
}) {
  const { cores } = useTema();
  return (
    <Pressable
      onPress={aoTocar}
      disabled={!aoTocar}
      accessibilityRole={aoTocar ? 'button' : undefined}
      style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', gap: 10 }, pressed && { opacity: 0.6 }]}>
      <Avatar nome={nome} />
      <View style={{ flex: 1, flexDirection: 'row', alignItems: 'center', gap: 6 }}>
        <Texto style={{ flexShrink: 1 }}>{nome}</Texto>
        {querServir && (
          <Ionicons name="hand-left-outline" size={18} color={cores.confirmada} accessibilityLabel="Quer servir" />
        )}
      </View>
      {!!detalhe && <Suave>{detalhe}</Suave>}
      {aoTocar && <Ionicons name="chevron-forward" size={16} color={cores.textoSuave} />}
    </Pressable>
  );
}

const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`;

/** Cartão com as pessoas de uma situação; com `detalhe`, tocar abre os dias da pessoa para escalar. */
function Lista({
  titulo,
  texto,
  pessoas,
  detalhe,
}: {
  titulo: string;
  texto: string;
  pessoas?: RespostaDoMes[];
  detalhe: (pessoa: RespostaDoMes) => string;
}) {
  if (!pessoas?.length) return null;
  return (
    <Cartao style={{ gap: 10 }}>
      <View style={{ gap: 2 }}>
        <Rotulo>
          {titulo} ({pessoas.length})
        </Rotulo>
        <Suave>{texto}</Suave>
      </View>
      {pessoas.map((pessoa) => (
        <Pessoa
          key={pessoa.id}
          nome={pessoa.nome}
          detalhe={detalhe(pessoa)}
          querServir={!!pessoa.ofertas}
          aoTocar={() => router.push({ pathname: '/lider/pessoa/[id]', params: { id: pessoa.id } })}
        />
      ))}
    </Cartao>
  );
}

/**
 * Disponibilidade da equipe no mês: quem falta (e o pedido, só app ou e-mail e app) e quem marcou,
 * quer servir ou já está escalado, que abre os dias da pessoa para escalar.
 */
export default function PedirDisponibilidade() {
  const [equipe, setEquipe] = useState<number>();
  const [mes, setMes] = useState(MESES[1].valor); // padrão: próximo mês, como no servidor
  const [ano, numeroDoMes] = mes.split('-').map(Number);
  const consulta = useDisponibilidadeDaEquipe({ equipe, ano, mes: numeroDoMes });
  const pedir = usePedirDisponibilidade();
  const dados = consulta.data;
  const nomeDoMes = MESES.find((m) => m.valor === mes)?.rotulo.toLowerCase() ?? '';

  function enviar(canal: PedidoDeDisponibilidade['canal']) {
    if (!dados?.equipe_id) return;
    const pedido = { equipe_id: dados.equipe_id, ano, mes: numeroDoMes, canal };
    const porOnde = canal === 'app' ? 'um aviso no app' : 'um aviso no app e um e-mail';
    Alert.alert('Pedir disponibilidade', `Quem está em "Faltam marcar" em ${nomeDoMes} recebe ${porOnde}.`, [
      { text: 'Voltar', style: 'cancel' },
      {
        text: 'Enviar',
        onPress: () =>
          pedir.mutate(pedido, {
            onSuccess: ({ faltantes }) =>
              Alert.alert(
                'Pedido enviado',
                faltantes ? 'Quem está em "Faltam marcar" vai receber o pedido.' : 'Ninguém da equipe falta marcar.',
              ),
          }),
      },
    ]);
  }

  const naoFaltam = dados ? dados.membros - dados.faltantes.length : 0;
  // Marcou disponibilidade ou se ofereceu: uma lista só, por nome.
  const responderam = [...(dados?.marcaram ?? []), ...(dados?.querem_servir ?? [])].sort((a, b) =>
    a.nome.localeCompare(b.nome, 'pt-BR'),
  );

  return (
    <Tela aoAtualizar={() => consulta.refetch()}>
      <Cartao style={{ gap: 12 }}>
        {dados && dados.equipes.length > 1 && (
          <LinhaDeFiltro
            titulo="Equipe"
            opcoes={dados.equipes.map((e) => ({ valor: String(e.id), rotulo: e.nome }))}
            valor={String(dados.equipe_id)}
            aoEscolher={(valor) => setEquipe(Number(valor))}
          />
        )}
        <LinhaDeFiltro titulo="Mês" opcoes={MESES} valor={mes} aoEscolher={setMes} />
      </Cartao>

      <Estado consulta={consulta} />
      {dados && (
        <>
          <Lista
            titulo="Marcaram ou querem servir"
            texto="Toque na pessoa para ver os dias dela e escalar. A mãozinha é de quem se ofereceu para vagas da equipe."
            pessoas={responderam}
            detalhe={(p) =>
              [p.marcados && plural(p.marcados, 'data', 'datas'), p.ofertas && plural(p.ofertas, 'oferta', 'ofertas')]
                .filter(Boolean)
                .join(' · ')
            }
          />
          <Lista
            titulo="Já escalados"
            texto={`Já têm escala na equipe em ${nomeDoMes}. Não recebem o pedido.`}
            pessoas={dados.escalados}
            detalhe={(p) => plural(p.escalas ?? 0, 'escala', 'escalas')}
          />

          {!!dados.so_outras_equipes?.length && (
            <Cartao style={{ gap: 10 }}>
              <View style={{ gap: 2 }}>
                <Rotulo>Só para outras equipes ({dados.so_outras_equipes.length})</Rotulo>
                <Suave>Marcaram disponibilidade em {nomeDoMes}, mas escolheram não servir nesta equipe.</Suave>
              </View>
              {dados.so_outras_equipes.map((pessoa) => (
                <Pessoa key={pessoa.id} nome={pessoa.nome} />
              ))}
            </Cartao>
          )}

          <Cartao style={{ gap: 12 }}>
            <View style={{ gap: 4 }}>
              <Subtitulo>
                {dados.faltantes.length === 0
                  ? 'Ninguém falta marcar 🙌'
                  : dados.faltantes.length === 1
                    ? '1 pessoa ainda não marcou'
                    : `${dados.faltantes.length} pessoas ainda não marcaram`}
              </Subtitulo>
              <Suave>
                {naoFaltam} de {dados.membros} já marcaram, querem servir ou estão escalados em {nomeDoMes}
              </Suave>
            </View>
            <Progresso feito={naoFaltam} total={dados.membros} />
            {dados.faltantes.length > 0 && (
              <View style={{ gap: 10 }}>
                <Rotulo>Faltam marcar</Rotulo>
                {dados.faltantes.map((pessoa) => (
                  <Pessoa key={pessoa.id} nome={pessoa.nome} />
                ))}
              </View>
            )}
          </Cartao>

          <Erro erro={pedir.error} />
          {dados.faltantes.length > 0 && (
            <View style={{ gap: 8 }}>
              <Suave>Só quem está em "Faltam marcar" recebe o pedido.</Suave>
              <Botao
                titulo="Pedir pelo app"
                carregando={pedir.isPending && pedir.variables?.canal === 'app'}
                aoTocar={() => enviar('app')}
              />
              <Botao
                titulo="Pedir pelo app e por e-mail"
                variante="secundario"
                carregando={pedir.isPending && pedir.variables?.canal === 'todos'}
                aoTocar={() => enviar('todos')}
              />
            </View>
          )}
        </>
      )}
    </Tela>
  );
}
