# Lonely Wallet v7.0.45

## 📚 Evolução desde a v7.0.44

**Período consolidado:** 21/12/2026 a 01/01/2027  
**Versão anterior documentada:** Lonely Wallet v7.0.44  
**Versão resultante:** Lonely Wallet v7.0.45  
**Cliente Android:** v7.0.42, sem alterações neste ciclo  
**Commit de referência da release:** `3646cc7b5d571be56528df4d898fe9ea51f03928`  
**Repositório:** [`L0nker/lonely-wallet`](https://github.com/L0nker/lonely-wallet)

Esta versão reúne melhorias e correções em integração Pluggy, proventos, cotações, cálculos financeiros, distribuição da carteira, segurança, interface e declaração de Imposto de Renda.

O destaque do ciclo é a criação da página **Imposto de Renda**, que organiza posições, rendimentos e operações por ficha da declaração, apresenta descrições para conferência e cópia e mantém a marcação dos itens já revisados por ano-base.

A arquitetura permanece em **Python/Flask + SQLite + Docker**. Não houve migração para FastAPI nem substituição dos bancos existentes.

---

## 1. 🧾 Nova página Imposto de Renda

### Objetivo

Reunir as informações financeiras disponíveis na carteira em uma prévia organizada para apoiar a conferência e o preenchimento da declaração anual.

### Alterações implementadas

- Adicionada a página **Imposto de Renda** à navegação, ao lado de Rankings.
- Criada seleção de ano-base com comportamento adequado ao período de declaração.
- Separadas as informações por ficha e código da Receita Federal.
- Criados quadros para **Bens e Direitos**, **Rendimentos Isentos e Não tributáveis**, **Rendimentos sujeitos à tributação exclusiva**, rendimentos do exterior e operações de renda variável.
- Incluídos fonte pagadora, empresa, CNPJ, tipo de ativo, código, valor e descrição do ano-base quando os dados estão disponíveis.
- Adicionadas descrições organizadas para copiar e conferir no programa da Receita Federal.
- Criada busca de CNPJ no Investidor10 para empresas e ativos cuja carteira não possui esse dado.
- Incluída a marcação dos itens já conferidos/declarados, persistida por ano-base.
- Criada barra de progresso que acompanha os itens marcados e volta a indicar pendência quando o valor de referência muda.
- Adicionadas informações sobre os caminhos das fichas e os critérios usados na classificação.
- Mantidos avisos quando faltam informações, histórico ou dados necessários para uma apuração confiável.

### Operações comuns, FIIs e day trade

- Criada apuração mensal de renda variável.
- Separados os resultados de operações comuns e day trade para ações.
- Prejuízos de operações comuns não compensam ganhos de day trade, e prejuízos de day trade permanecem em seu próprio controle.
- Preservada a apuração de FIIs/FIAGRO no regime de 20%, sem misturar esse resultado com o regime das ações.
- Incluídos base de cálculo, prejuízo acumulado, prejuízo a compensar, alíquota, imposto e DARF.
- Corrigido o tratamento de vendas sem compra correspondente registrada: o volume de vendas entra na verificação do limite e o resultado é identificado como incompleto.
- Corrigida a ordem de processamento de compras e vendas do mesmo dia.
- Evitada a contagem de conversões de ticker como day trade.

### Classificação fiscal e renda fixa

- Classificados rendimentos manuais conforme a natureza informada.
- Diferenciados dividendos, JCP, rendimentos financeiros e demais proventos.
- Ampliado o reconhecimento de instrumentos de renda fixa e títulos públicos, incluindo variações de siglas e nomes completos.
- Ajustado o enquadramento de poupança, LCI, LCA, CDCA, letras hipotecárias, CDA, Warrant Agropecuário, LCD e debêntures.
- Diferenciadas debêntures incentivadas e debêntures de infraestrutura sujeitas à Lei 14.801/2024.
- Aplicadas regras de transição fiscal de renda fixa a partir de 2027, considerando os metadados contratuais disponíveis.
- Preservado o enquadramento de ativos de renda variável cujos tickers poderiam ser confundidos com siglas de renda fixa.
- Corrigidos os limites de identificação de siglas para evitar classificações incorretas.

### Resultado esperado

A página apresenta uma visão estruturada dos dados disponíveis e dos cálculos realizados, sem preencher informações ausentes com valores inventados. A prévia exige conferência pelo contribuinte e não substitui a validação das regras e dos dados no programa oficial da Receita Federal.

---

## 2. 🔄 Pluggy: sincronização retomável e conciliação

### Problemas identificados

Sincronizações longas podiam repetir etapas já concluídas após uma interrupção. Também havia situações em que a classificação de ativos concorria com operações no próprio banco, além de duplicidades em compras manuais completadas posteriormente pela instituição.

### Alterações implementadas

- Otimizada a importação de investimentos por conexão.
- Criado checkpoint persistente após cada investimento processado com sucesso.
- A retomada usa a última execução interrompida e continua a partir do último investimento confirmado.
- Evitada a retomada por checkpoints antigos que não correspondem à execução mais recente.
- Preservada a compatibilidade com estados de progresso já existentes.
- Corrigida a concorrência que podia fazer a sincronização bloquear o próprio banco durante a classificação dos ativos.
- Reduzidas consultas desnecessárias de transações individuais para investimentos de renda fixa.
- Preservado o tratamento de operações executadas, transferências, amortizações e resgates quando há dados suficientes.
- Mantidos dividendos, JCP e juros/rendimentos na área de Proventos, sem convertê-los em alteração de quantidade de cotas.

### Conciliação e integridade

- Corrigida a interpretação de datas de negociação recebidas em formatos UTC.
- Evitada a duplicação de cotas quando uma compra manual é completada com a quantidade confirmada pela Pluggy.
- Corrigidas linhas já duplicadas pela sincronização anterior, sem inflar novamente quantidade ou custo.
- Preservados lançamentos manuais, edições e referências externas usadas para identificar a origem da operação.
- Mantido o tratamento de posições informativas recebidas por fotografia, sem transformá-las em compras fictícias.

### Resultado esperado

A sincronização pode continuar após interrupções sem reprocessar toda a conexão e com menor risco de duplicar operações ou bloquear o banco financeiro.

---

## 3. 💸 Proventos: amortizações e detalhes por ativo

### Alterações implementadas

- Passaram a ser apresentados e persistidos detalhes de proventos pagos, incluindo data-com, quantidade e valor por ativo quando disponíveis.
- Padronizada a data-com compartilhada entre registros que representam o mesmo evento.
- Valores estimados são diferenciados dos valores confirmados pela instituição.
- A estimativa de data-com é evitada quando existem eventos ambíguos.
- Amortizações passaram a integrar a lista de proventos, os totais e os gráficos correspondentes.
- Incluída recuperação de quantidade elegível para amortizações por meio do histórico de posições Pluggy.
- Amortizações oficiais podem ser reconhecidas mesmo quando não há um crédito correspondente recebido pela Pluggy, desde que exista base histórica suficiente.
- Evitada a fusão indevida de amortizações distintas com o mesmo valor.
- A sincronização de investimentos passou a atualizar também os dados históricos de FIIs pertinentes.
- Corrigido o cálculo da rentabilidade para não tratar uma posição proveniente somente de fotografia Pluggy como ganho do mês.

### Filtros e interface

- O filtro inicial de **Meus proventos** passou a exibir todos os status.
- Padronizados os seletores de período e status com o restante da interface.
- Removidos controles visuais redundantes e estilos antigos de seleção.
- Corrigidos alinhamento, recuo e largura das tabelas de proventos em telas menores.
- Ajustadas as margens para manter tabelas e filtros no mesmo eixo visual.

### Resultado esperado

A área de Proventos passa a reunir pagamentos, amortizações e detalhes por ativo de forma mais consistente, preservando a diferença entre dados confirmados e estimativas.

---

## 4. 📈 Cotações, histórico e rentabilidade

### Cotações

- Removidas restrições que impediam a rotina de cotação de consultar dados fora da janela tradicional de pregão.
- Preservada a informação do estado do pregão sem usar esse estado como bloqueio geral da atualização.
- Corrigida a interpretação de timestamps que contêm apenas a data.
- Reforçada a integridade dos snapshots persistidos de cotação.
- Bloqueadas cotações com timestamp futuro antes de gravar os dados nos bancos e caches.
- Preços futuros inválidos deixam de contaminar a rentabilidade histórica.
- Criado caminho de recuperação quando um timestamp futuro corrompido impede a atualização normal.
- Mantido o último preço válido quando uma fonte não fornece uma nova cotação confiável.

### Rentabilidade e indicadores

- Corrigidos textos dos cards para distinguir retorno acumulado de média mensal.
- Ajustada a descrição dos valores usados no cálculo de rentabilidade.
- Corrigida a rentabilidade histórica para ignorar datas futuras.
- Impedidos eventos sem classificação de inflar os cálculos do indicador Bazin.
- Reforçada a integridade dos snapshots usados nos cálculos da carteira.

### Resultado esperado

A carteira evita incorporar preços com datas inválidas e mantém os indicadores coerentes com as referências temporais e os dados efetivamente disponíveis.

---

## 5. 🏷️ Ativos, operações e distribuição

### Lançamentos

- Organizados os lançamentos em cartões separados por classe de ativo.
- Preservados filtros independentes por classe e pesquisa por ticker.
- Ajustadas as larguras internas das tabelas para aproveitar o espaço dos cartões.
- Removida a linha visual redundante acima dos cabeçalhos das tabelas de lançamentos por tipo de ativo.
- Mantidas as operações históricas e os vínculos de origem.

### Distribuição da carteira

- Corrigido o desfazer de eventos corporativos para não descontar duas vezes a mesma quantidade.
- Entradas inválidas de percentuais deixam de causar erro interno na distribuição.
- Melhorada a resposta dos controles de ajuste por pressionamento contínuo.
- Ajustados os estados e a disposição da distribuição em dispositivos móveis.

### Eventos corporativos e custo

- Corrigido o uso do custo de fotografias Pluggy em conversões quando o histórico local é parcial.
- Preservada a validação de quantidade e custo antes da aplicação de eventos.
- Mantido o histórico de auditoria e o fluxo de confirmação do usuário.

### Resultado esperado

Operações, distribuição e conversões preservam melhor a consistência das quantidades e dos custos registrados, sem aplicar alterações duplicadas.

---

## 6. ⚙️ Primeiro acesso, configurações e experiência de uso

- Adicionado tutorial de primeira utilização para web e mobile.
- Ajustado o fluxo de primeiro acesso e a configuração inicial da distribuição.
- Novas carteiras deixam de receber metas predefinidas sem escolha do usuário.
- A configuração de APIs é apresentada após a primeira gravação, sem interromper o início de uso.
- Removidos provedores que não possuíam integração funcional no catálogo.
- Organizados os cartões de Configurações e os recursos de gerenciamento de usuários.
- Preservada a largura da área de configurações para usuários sem permissões administrativas.
- Ajustada a apresentação das opções de conta e exclusão.
- Corrigido o comportamento do menu de ações em dispositivos móveis após a seleção de uma opção.
- Removida da documentação a edição Full Android descontinuada.
- Atualizado o guia de instalação e conexão do APK Android.

---

## 7. 🔐 Segurança, validação e integridade dos dados

### Autenticação e contas

- Reforçado o limite de tentativas de PIN, com bloqueio vinculado à conta para evitar que a troca de IP contorne a proteção.
- Preservada a separação de dados por usuário e carteira.
- Corrigidos fluxos de encerramento de sessão e exclusão de contas.
- A exclusão não sinaliza como pendência arquivos externos que não existem.

### Arquivos e backups

- Reforçada a proteção de caminhos utilizados pela limpeza e exclusão de dados.
- Bloqueada a exclusão através de diretórios com links simbólicos que poderiam redirecionar a operação para fora da área permitida.
- Preservada a organização de backups por carteira.
- Mantidos os controles de integridade dos bancos e dos arquivos persistidos.

### Entradas e exportações

- Entradas extremas e identificadores fora do limite do SQLite recebem tratamento controlado, sem provocar erro interno.
- Preservada a notação científica durante a normalização de valores financeiros.
- Corrigida a conversão de valores com expoentes e formatos monetários.
- Validado o ano usado na apuração de DARF com dígitos ASCII.
- Mantida a proteção das exportações contra injeção de fórmulas em CSV e XLSX.

### Resultado esperado

As rotinas de autenticação, limpeza, backup, cálculo e exportação rejeitam mais entradas inválidas e reduzem o risco de operações fora do escopo da carteira.

---

## 8. 🎨 Interface e responsividade

- Padronizados filtros, seletores segmentados e estados de seleção.
- Corrigidas margens e alinhamentos de tabelas de Proventos, Lançamentos, Patrimônio e Configurações.
- Melhorada a disposição dos cartões de configuração em telas menores.
- Corrigidas rolagens e interações de seletores na distribuição mobile.
- Ajustado o redimensionamento do gráfico de reservas ao alternar para a visualização completa de Proventos.
- Mantidos os padrões de cores dos temas claro e escuro.

### Página Análise

A tag original da v7.0.45 também continha a página experimental de Análise da carteira. Após a publicação dessa tag, a página e seus arquivos exclusivos foram removidos da linha principal por decisão de escopo. Essa remoção posterior não altera o conteúdo histórico do pacote anexado à tag v7.0.45.

---

## 9. 🧪 Testes e validação

A cobertura automatizada foi ampliada para incluir regressões relacionadas a:

- Tutorial de primeira utilização e fluxos de configuração inicial.
- Retomada de sincronização Pluggy e checkpoint por investimento.
- Conciliação de compras manuais com operações confirmadas pela instituição.
- Detalhes de proventos pagos, data-com e amortizações.
- Filtros e tabelas responsivas de Proventos e Lançamentos.
- Snapshots de cotação, timestamps futuros e rentabilidade histórica.
- Cálculos de custo, distribuição e eventos corporativos.
- Classificação fiscal de rendimentos, instrumentos de renda fixa e debêntures.
- Operações comuns, day trade, prejuízos compensáveis e DARF.
- Marcação de itens declarados por ano-base.
- Segurança de PIN, exclusão de contas e proteção contra links simbólicos.
- Renderização de templates e funcionamento dos componentes JavaScript.

A validação automatizada deve ser consultada no histórico de GitHub Actions associado ao commit de cada publicação; resultados de uma execução posterior não são atribuídos retroativamente ao commit da tag.

---

## 10. ⚙️ Compatibilidade e preservação

- Mantida a arquitetura **Python/Flask + SQLite**.
- Mantida a execução por Docker.
- Preservados os bancos separados de ativos, tokens e usuários, além das rotinas de migração legada.
- Mantido o armazenamento persistente em `/data`.
- Mantida a publicação da interface na porta externa `8085` e interna `8080`.
- Mantido o volume padrão `/DATA/AppData/lonely-wallet/data:/data`.
- Mantida a integração Pluggy, com gerenciamento de credenciais e conexões separado das APIs de cotações.
- Cliente Android permanece na versão **7.0.42**, sem alterações neste ciclo.
- O APK incluído é um build debug para instalação e testes.
- Windows, macOS e Linux desktop utilizam a interface web no navegador conectado ao servidor.
- iPhone e iPad utilizam a interface web pelo Safari; não há aplicativo iOS nativo nesta versão.
- Compatibilidade preservada com Docker, ZimaOS e CasaOS.

---

## ✅ Resumo da versão

**Versão do servidor:** 7.0.45  
**Versão anterior:** 7.0.44  
**Período consolidado:** 21/12/2026 a 01/01/2027  
**Cliente Android:** 7.0.42  
**Commit de referência:** `3646cc7b5d571be56528df4d898fe9ea51f03928`

### Principais evoluções

- Nova página de Imposto de Renda, organizada por ficha e código.
- Apuração mensal de operações comuns, day trade e FIIs.
- Classificação fiscal ampliada para rendimentos e títulos de renda fixa.
- Marcação persistente de itens conferidos por ano-base.
- Sincronização Pluggy retomável, com checkpoint por investimento.
- Conciliação de operações manuais e importadas sem duplicação de cotas.
- Inclusão de amortizações e detalhes por ativo na área de Proventos.
- Proteção de cotações contra timestamps futuros e dados históricos inválidos.
- Correções em rentabilidade, custo, distribuição e eventos corporativos.
- Melhorias de responsividade, filtros, configurações e experiência de primeiro acesso.
- Reforço de segurança em PIN, exclusões, caminhos de arquivos e backups.

**Resultado:** a v7.0.45 amplia a cobertura fiscal da carteira, torna a sincronização Pluggy mais recuperável, melhora o tratamento de proventos e amortizações e reforça a consistência dos cálculos financeiros e a proteção dos dados persistidos.

**Próxima versão:** utilizar a v7.0.45 como referência histórica para as próximas evoluções do servidor.
