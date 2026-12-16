# Lonely Wallet | Adendo à release v7.0.37

## 📚 Atualização complementar após a referência original

**Release-base:** Lonely Wallet v7.0.37  
**Período complementar:** 09/12/2026 a 16/12/2026  
**Commit de referência da release original:** `f6ec70c6c41a2fff1704c5cfc8704e47afd4a27f`  
**Commit consolidado da main:** `85d58956eb5aff41c7415cbbc228cc69f8c66ec2`  
**Commits posteriores à referência:** 129  
**Repositório:** `L0nker/lonely-wallet`

Este adendo complementa a Parte II das notas da v7.0.37. Ele cobre somente as alterações posteriores ao commit de referência indicado na release original, sem repetir as melhorias já documentadas até `f6ec70c`.

**Comparação completa:** https://github.com/L0nker/lonely-wallet/compare/f6ec70c6c41a2fff1704c5cfc8704e47afd4a27f...85d58956eb5aff41c7415cbbc228cc69f8c66ec2

---

## 🧾 25. Conciliação da carteira com snapshots da Pluggy

### Problema identificado

Snapshots recebidos posteriormente da Pluggy podiam representar uma posição anterior às operações manuais registradas localmente. Sem uma camada de conciliação, uma venda ou compra manual recente podia deixar de aparecer corretamente após uma sincronização.

### Alterações implementadas

- As operações do livro-razão local passam a ser aplicadas depois dos snapshots de posição da Pluggy.
- Compras e vendas manuais permanecem sobrepostas ao snapshot externo, inclusive quando a operação manual e o snapshot têm a mesma data.
- Operações manuais do mesmo dia prevalecem sobre posições externas desatualizadas.
- As linhas de conciliação preservam o ticker do ativo para identificar corretamente cada posição.
- Foram adicionadas proteções e testes para o ciclo de vida da sobreposição de operações diante de snapshots antigos.

### Resultado esperado

A sincronização externa não apaga nem neutraliza operações manuais mais recentes. O saldo da carteira continua refletindo o histórico local conciliado com a informação da instituição.

---

## 💸 26. Totais de proventos e lucro da carteira

### Alterações implementadas

- O card de lucro total passa a considerar o total de proventos efetivamente recebidos ao longo da vida da carteira.
- Proventos recebidos de ativos que já foram vendidos continuam compondo o total histórico.
- O snapshot e o cache da visão de 12 meses podem ser reconstruídos a partir do livro-razão histórico de recebimentos, evitando que o total vitalício seja limitado às posições atualmente abertas.
- Foram adicionadas validações para diferenciar o total histórico recebido do recorte dos últimos 12 meses.

### Resultado esperado

O lucro total mantém o histórico de proventos recebidos, mesmo depois da venda de um ativo, sem confundir esse valor com pagamentos futuros ou apenas anunciados.

---

## 📉 27. Evolução do patrimônio: ganho e perda de capital separados

### Alterações implementadas

- O gráfico de evolução do patrimônio passou a separar **Ganho de Capital** e **Perda de Capital** em séries distintas.
- A perda de capital utiliza uma legenda e uma representação visual próprias.
- Valores zerados são filtrados nos tooltips para evitar informações redundantes.
- A separação foi aplicada também ao cenário de histórico parcial, no qual o gráfico utiliza a valorização ou o prejuízo atual como complemento dos aportes registrados.

### Resultado esperado

Ganhos e perdas deixam de compartilhar uma única série com cores variáveis e passam a ser identificados separadamente na legenda e nos tooltips.

---

## 🔄 28. Resumo e Proventos: atualização automática

### Resumo

- Removido o botão de atualização manual da página Resumo.
- A tela passa a consultar automaticamente o snapshot persistente do dashboard.
- A consulta automática do snapshot ocorre em ciclos de 60 segundos, somente quando o Resumo está visível e a página não está oculta.
- O snapshot só é aplicado quando existe uma versão salva mais recente e não há atualização ou mutação concorrente.
- A inicialização utiliza os dados persistidos e evita iniciar uma atualização completa redundante quando o snapshot já está disponível.
- O indicador informa a atualização automática quando um snapshot novo é aplicado.

### Proventos

- Removido o botão de atualização manual do histórico.
- A sincronização passa a ocorrer pelo agendador local e pelos dados persistidos.
- A página visível acompanha automaticamente novos snapshots do dashboard, sem iniciar uma sequência manual de sincronização.

### Resultado esperado

Resumo e Proventos deixam de depender de comandos manuais para refletir os dados renovados em segundo plano. A interface apresenta snapshots persistidos enquanto as consultas externas seguem sua fila de atualização.

---

## 🗃️ 29. Cache persistente e atualização em segundo plano

### Alterações implementadas

- Ampliado o uso de snapshots persistidos no SQLite da carteira para reutilizar respostas válidas entre ciclos e reinicializações.
- Snapshots brutos da Pluggy passam a preservar:
  - dados do item e da conexão;
  - posições de investimento;
  - movimentações de investimento.
- Respostas vazias não substituem uma fotografia válida anterior.
- O dashboard pode ser reconstruído a partir das cotações persistidas, sem repetir consultas de mercado desnecessárias.
- A fila de atualização passou a processar um ativo da carteira ou uma série de benchmark por tarefa.
- Classificações patrimoniais e dados de benchmarks foram incorporados à rotina de snapshots em segundo plano.
- Foram adicionadas proteções contra reconstruções duplicadas do dashboard e tarefas sobrepostas durante a inicialização.
- Consultas já antecipadas podem ser reutilizadas pelos ciclos seguintes, evitando repetir a mesma busca.

### Benchmarks e visão geral do mercado

- Cada série de benchmark mantém seu próprio snapshot e indicador de defasagem.
- A atualização de benchmarks ocorre de forma sequencial, uma série por tarefa.
- As páginas públicas de índices, moedas e commodities passaram a utilizar cache de cinco minutos.

### Resultado esperado

O aplicativo reutiliza dados persistidos e distribui as atualizações em pequenas tarefas. Isso reduz picos de processamento e chamadas externas repetidas no Docker.

---

## 🚦 30. Controle de chamadas externas e limites dos provedores

### Alterações implementadas

- As chamadas HTTP externas passaram a compartilhar uma trava global, evitando consultas simultâneas entre workers de cotações, Pluggy, indicadores e páginas de mercado.
- A atualização de cotações da carteira passou a processar um ticker por vez.
- O processamento de módulos de provedores foi reorganizado para execução sequencial, removendo workers paralelos que competiam pelas mesmas fontes.
- O agendador consulta um item da Pluggy por ciclo e devolve o controle à fila de cache antes de iniciar outra tarefa.
- Os ciclos coordenam a conclusão dos workers de dashboard, proventos e Pluggy para evitar sobreposição.
- Foram configurados intervalos conservadores entre chamadas externas, com parâmetros específicos para provedores.
- Os intervalos do BRAPI Sandbox e do CoinGecko público podem respeitar configurações de plano e limites próprios.
- Cooldowns e intervalos de nova tentativa foram cobertos por testes.
- As esperas de limite de chamadas foram desativadas apenas nos testes que usam provedores simulados, mantendo o comportamento de produção.

### Resultado esperado

As consultas externas são distribuídas e serializadas. A rotina reduz concorrência, respeita limites de API e evita que a atualização de um provedor sobrecarregue as demais tarefas.

---

## 🕒 31. Cotação: validade, fallback e horário de atualização

### Alterações implementadas

- Adicionada validação de atualidade da cotação, com limite de dez minutos para considerar uma cotação intradiária recente durante a sessão de mercado.
- Incorporado parser para cotações exibidas nos destaques do Investidor10 e fallback para campos que não estejam disponíveis na fonte principal.
- Preservados os timestamps intradiários recebidos do Yahoo Finance.
- Datas sem horário permanecem diferenciadas de timestamps intradiários; uma data diária não é tratada como horário de atualização.
- Exposto ao Resumo o horário em que a fonte foi consultada, separado da data/hora da cotação.
- Cotações sem confirmação não reutilizam indevidamente timestamps antigos de uma resposta anterior.
- Corrigidos casos de fallback do Investidor10 para ativos existentes apenas na carteira Pluggy e de normalização Unicode no parser.
- O tooltip de Preço Atual passou a apresentar o rótulo **“Atualizado: data às horário”**, usando a informação de data e horário disponível.

### Resultado esperado

O usuário consegue distinguir a referência temporal da cotação do momento em que a aplicação consultou a fonte. Dados sem timestamp válido não são apresentados como se fossem atualizações recentes.

---

## 🎨 32. Cabeçalho, atalhos e estado visual

### Alterações implementadas

- Removido o atalho independente do Investidor10 do cabeçalho.
- Restaurado o atalho azul de Adicionar lançamento no cabeçalho mobile, preservando o padrão visual validado para esse controle.
- Atualizada a cor do botão Sair para o tom bordô `#852D43`.
- Movido o botão de Configurações para ficar imediatamente à direita de Favoritos.
- Simplificada a apresentação do indicador de status do cache em segundo plano.
- Restaurado o feedback de hover da S Pen no controle de atualização do Resumo.
- O README foi ajustado para não documentar o atalho do Investidor10 que deixou de existir.

### Resultado esperado

O cabeçalho fica alinhado à organização atual dos atalhos, e o indicador de atualização apresenta o estado de forma mais direta.

---

## 📐 33. Tabela Meus ativos: alinhamento de títulos e conteúdo

### Alterações implementadas

- O cabeçalho e as linhas utilizam a mesma definição proporcional de colunas, compartilhando o `colgroup`, padding e eixo de alinhamento.
- O título **Ativo** fica alinhado à esquerda, junto ao início dos ícones e nomes dos ativos.
- As demais colunas ficam alinhadas ao eixo dos valores, badges e controles correspondentes.
- A seta de ordenação de Saldo é posicionada de forma absoluta, sem deslocar o texto do título.
- A correção é aplicada ao componente compartilhado, incluindo Renda Fixa, FIIs, Ações e as demais categorias e colunas adicionais.

### Resultado esperado

Os títulos das colunas passam a acompanhar o conteúdo de cada linha, sem ajustes visuais individuais por categoria.

---

## 📱 34. Cards mobile de ativos: botão Opções

### Alterações implementadas

- O botão de três pontos dos cards de ativos passa a ficar alinhado à direita no mobile.
- O botão utiliza sua largura natural, sem expandir por toda a célula.
- Quando o rótulo Opções é exibido, ele também fica alinhado à direita.
- A regra é aplicada ao componente compartilhado para todas as categorias.
- O menu continua limitado à área visível da tela e acompanha a borda direita do botão.
- A cobertura inclui as larguras de 360 px, 390 px e 430 px.
- O desktop não recebe a regra específica de alinhamento mobile.

### Resultado esperado

O controle de opções fica encostado à borda direita interna do card, sem alterar cores, fontes, dimensões ou os demais campos.

---

## 🧪 35. Testes, documentação e validação

### Cobertura adicionada ou ampliada

- Conciliação de operações manuais com snapshots Pluggy antigos e do mesmo dia.
- Totais vitalícios de proventos e reconstrução de snapshots de 12 meses.
- Separação entre ganho e perda de capital no gráfico.
- Atualização automática do Resumo e de Proventos.
- Persistência de snapshots e execução sequencial de tarefas de cache.
- Intervalos de requisição e cooldowns de provedores.
- Parser do Investidor10, validade da cotação e preservação de timestamps.
- Alinhamento da tabela e posicionamento mobile do botão Opções.
- Sintaxe Jinja, regressões Python e runtime JavaScript.

### Validação do estado consolidado

- Execução GitHub Actions: **#855**.
- Testes Python, Jinja e JavaScript: aprovados.
- Construção e publicação da imagem Docker: aprovadas.
- Imagem publicada: `lonker/lonely-wallet:latest`.

**CI #855:** https://github.com/L0nker/lonely-wallet/actions/runs/49701191831

---

## ✅ 36. Resumo das melhorias complementares

O intervalo posterior à referência original ampliou principalmente:

- a consistência da conciliação entre operações manuais e dados Pluggy;
- a precisão dos totais históricos de proventos;
- a interpretação de ganhos e perdas de capital;
- a atualização automática do Resumo e de Proventos;
- a persistência e reutilização de snapshots;
- o controle sequencial de chamadas externas e limites de APIs;
- a validade e a apresentação temporal das cotações;
- o alinhamento da tabela Meus ativos e dos controles mobile.

**Estado consolidado do código:** `85d58956eb5aff41c7415cbbc228cc69f8c66ec2`  
**Versão declarada no arquivo VERSION:** `7.0.37`

Este adendo complementa as notas existentes da v7.0.37. Não altera o tag publicado, a versão declarada nem os artefatos Android já anexados à release.
