import Ionicons from '@expo/vector-icons/Ionicons';
import { isSameDay } from 'date-fns';
import { router, useFocusEffect } from 'expo-router';
import { useCallback } from 'react';
import { Platform, Pressable, View } from 'react-native';

import { useAuth } from '../../lib/auth';
import { hora } from '../../lib/datas';
import { AvisoSemEquipe } from '../../lib/equipe-ui';
import { CartaoDeEscala } from '../../lib/escala-ui';
import { useAcaoDeEscala, useEscalas, useHome, useMarcarNovidadesVistas } from '../../lib/hooks';
import { useNotificacoes } from '../../lib/push';
import { useTema } from '../../lib/tema';
import { Escala, Home } from '../../lib/types';
import { Botao, Cartao, Erro, Estado, Etiqueta, Logo, Suave, Subtitulo, Tela, Texto, Titulo } from '../../lib/ui';

const PROXIMAS = 3;

/** Destaque de uma escala de hoje, com confirmação direto no cartão se ainda estiver pendente. */
function CartaoDeHoje({ escala }: { escala: Escala }) {
  const { cores } = useTema();
  const acao = useAcaoDeEscala(escala.id);
  return (
    <Pressable onPress={() => router.push({ pathname: '/escala/[id]', params: { id: escala.id } })}>
      <Cartao style={{ borderColor: cores.primaria, borderWidth: 2 }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <Ionicons name="today-outline" size={22} color={cores.primaria} />
          <Subtitulo style={{ color: cores.primaria }}>Você serve hoje às {hora(escala.evento.data_inicio)}</Subtitulo>
        </View>
        <Texto>{escala.evento.nome}</Texto>
        <Suave>
          {escala.funcao} · {escala.equipe}
        </Suave>
        {escala.confirmada ? (
          <Etiqueta texto="Presença confirmada" cor={cores.confirmada} />
        ) : (
          <>
            <Erro erro={acao.error} />
            <Botao
              titulo="Confirmar presença"
              carregando={acao.isPending}
              aoTocar={() => acao.mutate({ tipo: 'confirmar' })}
            />
          </>
        )}
      </Cartao>
    </Pressable>
  );
}

/** Pede para ativar as notificações quando estão bloqueadas: é por elas que chegam escalas e lembretes. */
function CartaoDeNotificacoes() {
  const { cores } = useTema();
  const notificacoes = useNotificacoes();
  if (notificacoes.carregando || notificacoes.ativadas) return null;
  return (
    <Cartao style={{ borderColor: cores.pendente, borderWidth: 1 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
        <Ionicons name="notifications-off-outline" size={22} color={cores.pendente} />
        <Subtitulo>Notificações desativadas</Subtitulo>
      </View>
      <Texto>Sem elas você não fica sabendo quando for escalado nem recebe os lembretes antes do culto.</Texto>
      <Botao
        titulo={notificacoes.precisaDosAjustes ? 'Abrir os ajustes do celular' : 'Ativar notificações'}
        aoTocar={() => void notificacoes.ativar()}
      />
      {notificacoes.precisaDosAjustes && (
        <Suave>
          {Platform.OS === 'ios'
            ? 'Nos Ajustes, toque em Notificações e ative "Permitir Notificações".'
            : 'Nas configurações do app, toque em Notificações e ative.'}
        </Suave>
      )}
    </Cartao>
  );
}

/** Novidade ainda não vista: abre a lista (que marca como vista) ou some no "x". */
function CartaoDeNovidade({ home }: { home: Home }) {
  const { cores } = useTema();
  const marcar = useMarcarNovidadesVistas();
  if (!home.novidade) return null;
  const total = home.novidades_nao_vistas ?? 1;
  return (
    <Cartao style={{ borderColor: cores.primaria }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
        <Ionicons name="sparkles-outline" size={22} color={cores.primaria} />
        <Subtitulo style={{ flex: 1 }}>O que há de novo</Subtitulo>
        <Pressable
          onPress={() => marcar.mutate()}
          hitSlop={10}
          accessibilityRole="button"
          accessibilityLabel="Fechar as novidades">
          <Ionicons name="close" size={22} color={cores.textoSuave} />
        </Pressable>
      </View>
      <Texto>
        {total > 3
          ? `${total} novidades no app e no site`
          : total > 1
            ? `${home.novidade.titulo} e mais ${total - 1}`
            : home.novidade.titulo}
      </Texto>
      <Botao titulo="Ver novidades" variante="secundario" aoTocar={() => router.push('/novidades')} />
    </Cartao>
  );
}

export default function Inicio() {
  const { usuario } = useAuth();
  const home = useHome();
  const escalas = useEscalas();
  const dados = home.data;
  const semEquipe = dados?.em_equipe === false;

  // Escalas de hoje que ainda não terminaram vão para o destaque; as demais, para "Próximas escalas".
  const agora = new Date();
  const futuras = escalas.data ?? [];
  const deHoje = futuras.filter(
    (e) => isSameDay(new Date(e.evento.data_inicio), agora) && new Date(e.evento.data_fim) > agora,
  );
  const proximas = futuras.filter((e) => !deHoje.includes(e) && new Date(e.evento.data_fim) > agora).slice(0, PROXIMAS);

  // Ao voltar para o Início (de outra aba ou tela), o sino e os cartões se atualizam.
  const { refetch: recarregarHome } = home;
  useFocusEffect(
    useCallback(() => {
      void recarregarHome();
    }, [recarregarHome]),
  );

  const atualizar = () => Promise.all([home.refetch(), escalas.refetch()]);

  return (
    <Tela aoAtualizar={atualizar}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
        <Logo tamanho={44} />
        <Titulo>Olá, {usuario?.first_name || usuario?.username}</Titulo>
      </View>
      <Estado consulta={home} />
      {dados && (
        <>
          {semEquipe && <AvisoSemEquipe />}

          <CartaoDeNotificacoes />

          <CartaoDeNovidade home={dados} />

          {deHoje.map((escala) => (
            <CartaoDeHoje key={escala.id} escala={escala} />
          ))}

          {dados.escalas_pendentes > 0 && (
            <Cartao>
              <Subtitulo>
                {dados.escalas_pendentes === 1
                  ? 'Você tem 1 escala a confirmar'
                  : `Você tem ${dados.escalas_pendentes} escalas a confirmar`}
              </Subtitulo>
              <Botao titulo="Ver minhas escalas" aoTocar={() => router.navigate('/escalas')} />
            </Cartao>
          )}

          {!!dados.vagas_abertas && (
            <Cartao>
              <Subtitulo>Sua equipe precisa de ajuda</Subtitulo>
              <Texto>
                {dados.vagas_abertas === 1
                  ? 'Tem 1 vaga em aberto em que você pode se oferecer.'
                  : `Tem ${dados.vagas_abertas} vagas em aberto em que você pode se oferecer.`}
              </Texto>
              <Botao titulo="Ver vagas" variante="secundario" aoTocar={() => router.push('/vagas')} />
            </Cartao>
          )}

          <Subtitulo>Próximas escalas</Subtitulo>
          {escalas.isPending ? (
            <Estado consulta={escalas} />
          ) : proximas.length > 0 ? (
            <>
              {proximas.map((escala) => (
                <CartaoDeEscala key={escala.id} escala={escala} />
              ))}
              {futuras.length > deHoje.length + proximas.length && (
                <Pressable onPress={() => router.navigate('/escalas')} hitSlop={8} accessibilityRole="button">
                  <Suave style={{ textAlign: 'center' }}>Ver todas as escalas</Suave>
                </Pressable>
              )}
            </>
          ) : (
            <Suave>{deHoje.length ? 'Nenhuma outra escala marcada.' : 'Você não tem escalas futuras.'}</Suave>
          )}

          {!dados.tem_disponibilidade && !semEquipe && (
            <Cartao>
              <Subtitulo>Informe sua disponibilidade</Subtitulo>
              <Texto>Sem ela, a liderança não sabe quando pode contar com você.</Texto>
              <Botao
                titulo="Informar disponibilidade"
                variante="secundario"
                aoTocar={() => router.navigate('/disponibilidade')}
              />
            </Cartao>
          )}

          {(dados.falta_email || dados.falta_telefone) && (
            <Cartao>
              <Subtitulo>Complete seu contato</Subtitulo>
              <Texto>
                {dados.falta_email && dados.falta_telefone
                  ? 'Faltam seu e-mail e seu telefone com DDD.'
                  : dados.falta_email
                    ? 'Falta seu e-mail.'
                    : 'Falta seu telefone com DDD.'}
              </Texto>
              <Botao titulo="Atualizar contato" variante="secundario" aoTocar={() => router.push('/contato')} />
            </Cartao>
          )}
        </>
      )}
    </Tela>
  );
}
