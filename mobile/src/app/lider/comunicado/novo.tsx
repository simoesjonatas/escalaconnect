import { router } from 'expo-router';
import { useState } from 'react';
import { Alert } from 'react-native';

import { ChipsDeEscolha } from '../../../lib/formulario-lider';
import { useDestinosDoComunicado, useEnviarComunicado } from '../../../lib/hooks';
import { DestinoDoComunicado } from '../../../lib/types';
import { Botao, Campo, Cartao, Erro, Estado, Suave, Tela } from '../../../lib/ui';

const chave = (d: DestinoDoComunicado) => `${d.para}-${d.equipe_id ?? ''}`;

/** "23 pessoas: 18 no celular e 5 por e-mail". */
function quantos(d: DestinoDoComunicado) {
  const pessoas = `${d.pessoas} ${d.pessoas === 1 ? 'pessoa' : 'pessoas'}`;
  if (!d.por_email) return `${pessoas}, todas com o app`;
  if (!d.no_app) return `${pessoas}, todas por e-mail`;
  return `${pessoas}: ${d.no_app} no celular e ${d.por_email} por e-mail`;
}

/** Escrever um comunicado: o líder para a equipe; o admin também para todos do app ou só os líderes. */
export default function NovoComunicado() {
  const consulta = useDestinosDoComunicado();
  const enviar = useEnviarComunicado();
  const [escolhido, setEscolhido] = useState<string>();
  const [titulo, setTitulo] = useState('');
  const [texto, setTexto] = useState('');

  const destinos = consulta.data?.destinos ?? [];
  const maximo = consulta.data?.tamanho_maximo ?? 1000;
  // Sem escolha, vale a primeira equipe (o líder de uma equipe só não precisa escolher nada).
  const destino =
    destinos.find((d) => chave(d) === escolhido) ?? destinos.find((d) => d.para === 'equipe') ?? destinos[0];
  const pronto = !!destino && !!titulo.trim() && !!texto.trim() && destino.pessoas > 0;

  function confirmar() {
    if (!destino) return;
    Alert.alert(
      `Enviar para ${destino.rotulo}?`,
      `Vai para ${quantos(destino)}. Depois de enviado, não dá para desfazer.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Enviar',
          onPress: () =>
            enviar.mutate(
              { para: destino.para, equipe_id: destino.equipe_id, titulo: titulo.trim(), texto: texto.trim() },
              {
                onSuccess: () => {
                  Alert.alert('Comunicado enviado', `Enviado para ${quantos(destino)}.`);
                  router.back();
                },
              },
            ),
        },
      ],
    );
  }

  return (
    <Tela>
      <Estado consulta={consulta} vazio={consulta.data && destinos.length === 0 && 'Você não lidera nenhuma equipe.'} />
      {destino && (
        <>
          <Cartao style={{ gap: 14 }}>
            {destinos.length > 1 ? (
              <ChipsDeEscolha
                titulo="Para quem"
                opcoes={destinos.map((d) => ({ valor: chave(d), rotulo: d.rotulo }))}
                ativas={[chave(destino)]}
                aoTocar={setEscolhido}
              />
            ) : (
              <Suave>Para: {destino.rotulo}</Suave>
            )}
            <Suave>Vai para {quantos(destino)}.</Suave>
            <Campo
              rotulo="Título"
              value={titulo}
              onChangeText={setTitulo}
              maxLength={120}
              placeholder="Ex.: Ensaio no sábado"
            />
            <Campo
              rotulo="Mensagem"
              value={texto}
              onChangeText={setTexto}
              maxLength={maximo}
              multiline
              placeholder="Escreva o recado para o pessoal"
              style={{ minHeight: 140, textAlignVertical: 'top' }}
            />
            <Suave style={{ alignSelf: 'flex-end', fontSize: 12 }}>
              {texto.length}/{maximo}
            </Suave>
          </Cartao>
          <Erro erro={enviar.error} />
          <Botao titulo="Enviar comunicado" desabilitado={!pronto} carregando={enviar.isPending} aoTocar={confirmar} />
        </>
      )}
    </Tela>
  );
}
