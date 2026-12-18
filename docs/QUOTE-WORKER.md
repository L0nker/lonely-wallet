# Worker de cotações · servidor v7.0.44

## Agendamento independente da interface

O worker é iniciado pelo próprio processo do Lonely Wallet no container Docker. A eleição de instância usa lease no SQLite, evitando dois workers ativos quando há múltiplos processos ou reinicializações. O worker verifica o relógio a cada 15 segundos, mas só pode reservar uma janela de consulta a cada 15 minutos, entre 10:00 e 17:45, no fuso America/Sao_Paulo. Não executa consultas fora dessa janela.

A sequência usa a lista das fontes intradiárias configuradas, nesta ordem: Yahoo Finance, BRAPI (se houver token ativo) e HG Brasil (se houver credencial ativa). Com as três configuradas, a sequência diária é:

- 10:00 Yahoo Finance
- 10:15 BRAPI
- 10:30 HG Brasil
- 10:45 Yahoo Finance
- 11:00 BRAPI
- 11:15 HG Brasil
- ... até 17:45.

Cada janela consulta somente uma fonte. Se ela estiver em cooldown, sem credencial, sem margem de cota ou não retornar preço válido, o worker registra o motivo, preserva o último preço válido e não tenta outra API nessa mesma janela. A próxima fonte só será considerada no próximo slot agendado. Não há avanço imediato nem fallback em cascata durante o pregão.

Antes da chamada externa, a identidade do slot e a fonte escolhida são gravadas no SQLite. Isso impede que a reinicialização do container repita uma chamada que possa já ter sido enviada à API. O resultado, a telemetria e o cursor também são persistidos. As janelas perdidas durante uma indisponibilidade não são executadas em lote após o retorno; o worker aguarda o próximo slot futuro.

## Persistência e interface

O estado do agendamento, as cotações, os cooldowns e as métricas ficam nos bancos persistentes montados em /data. A lease impede execução concorrente. Reiniciar o Docker não apaga o cursor nem os preços.

A abertura da página, F5, navegação ou polling do navegador não chama provedores de cotação. A interface monta o Resumo exclusivamente com o último snapshot e as cotações já persistidas no SQLite. Quando o worker grava preços novos, reconstrói o snapshot do Resumo em segundo plano.

Bolsai e Dados B3 não fazem parte das três fontes intradiárias nem são chamadas pelo agendamento desta rotina. CoinGecko permanece em fluxo separado para criptoativos, sem participar da sequência Yahoo/BRAPI/HG Brasil.

## Validação operacional

O log deve mostrar a ativação do worker, a reserva do slot, a fonte escolhida, os ativos consultados, os preços atualizados, as falhas e os motivos de fontes puladas. O intervalo do slot é 900 segundos. O worker continua ativo mesmo quando nenhum navegador está conectado.
