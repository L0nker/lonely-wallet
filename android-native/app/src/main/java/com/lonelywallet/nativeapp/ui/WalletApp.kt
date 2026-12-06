package com.lonelywallet.nativeapp.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountBalance
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material.icons.filled.ReceiptLong
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DarkColorScheme
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.lonelywallet.nativeapp.data.DividendEntity
import com.lonelywallet.nativeapp.data.OperationEntity
import java.text.NumberFormat
import java.time.LocalDate
import java.util.Locale

private val WalletBackground = Color(0xFF101217)
private val WalletSurface = Color(0xFF1B2029)
private val WalletSurfaceAlt = Color(0xFF252C37)
private val WalletMint = Color(0xFF29C98A)
private val WalletMuted = Color(0xFF9AA5B5)
private val WalletRed = Color(0xFFFF7188)

private val WalletColors: DarkColorScheme = darkColorScheme(
    primary = WalletMint,
    onPrimary = Color(0xFF082318),
    secondary = Color(0xFF8CB9FF),
    background = WalletBackground,
    onBackground = Color(0xFFF4F6F9),
    surface = WalletSurface,
    onSurface = Color(0xFFF4F6F9),
    surfaceVariant = WalletSurfaceAlt,
    onSurfaceVariant = WalletMuted,
    error = WalletRed
)

private data class WalletTab(val label: String, val icon: ImageVector)

private val walletTabs = listOf(
    WalletTab("Início", Icons.Filled.Home),
    WalletTab("Ativos", Icons.Filled.AccountBalance),
    WalletTab("Lançamentos", Icons.Filled.ReceiptLong),
    WalletTab("Proventos", Icons.Filled.Payments),
    WalletTab("Ajustes", Icons.Filled.Settings)
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LonelyWalletNativeApp(viewModel: WalletViewModel) {
    val snapshot by viewModel.snapshot.collectAsStateWithLifecycle()
    val notice by viewModel.notice.collectAsStateWithLifecycle()
    var selectedTab by remember { mutableStateOf(0) }
    var showOperationDialog by remember { mutableStateOf(false) }
    var showDividendDialog by remember { mutableStateOf(false) }
    var quoteTarget by remember { mutableStateOf<String?>(null) }

    MaterialTheme(colorScheme = WalletColors) {
        Scaffold(
            containerColor = WalletBackground,
            topBar = {
                TopAppBar(
                    title = {
                        Column {
                            Text("Lonely Wallet", fontWeight = FontWeight.Bold)
                            Text(
                                "NATIVE  ·  DADOS NO APARELHO",
                                color = WalletMuted,
                                style = MaterialTheme.typography.labelSmall
                            )
                        }
                    },
                    colors = TopAppBarDefaults.topAppBarColors(
                        containerColor = WalletBackground,
                        titleContentColor = Color.White
                    )
                )
            },
            bottomBar = {
                NavigationBar(containerColor = WalletSurface) {
                    walletTabs.forEachIndexed { index, tab ->
                        NavigationBarItem(
                            selected = selectedTab == index,
                            onClick = { selectedTab = index },
                            icon = { Icon(tab.icon, contentDescription = tab.label) },
                            label = { Text(tab.label) }
                        )
                    }
                }
            },
            floatingActionButton = {
                when (selectedTab) {
                    1, 2 -> FloatingActionButton(
                        onClick = { showOperationDialog = true },
                        containerColor = WalletMint,
                        contentColor = Color(0xFF082318)
                    ) { Icon(Icons.Filled.Add, contentDescription = "Adicionar lançamento") }
                    3 -> FloatingActionButton(
                        onClick = { showDividendDialog = true },
                        containerColor = WalletMint,
                        contentColor = Color(0xFF082318)
                    ) { Icon(Icons.Filled.Add, contentDescription = "Adicionar provento") }
                }
            }
        ) { innerPadding ->
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
                    .background(WalletBackground)
            ) {
                if (notice != null) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(notice.orEmpty(), modifier = Modifier.weight(1f), color = WalletMint)
                        TextButton(onClick = viewModel::clearNotice) { Text("Fechar") }
                    }
                }
                when (selectedTab) {
                    0 -> DashboardScreen(snapshot)
                    1 -> AssetScreen(snapshot, onQuote = { quoteTarget = it })
                    2 -> OperationScreen(snapshot.operations, onDelete = viewModel::deleteOperation)
                    3 -> DividendScreen(snapshot.dividends)
                    else -> SettingsScreen(snapshot.positions.size)
                }
            }
        }

        if (showOperationDialog) {
            OperationDialog(
                onDismiss = { showOperationDialog = false },
                onSave = { ticker, name, type, side, quantity, price, date ->
                    viewModel.addOperation(ticker, name, type, side, quantity, price, date)
                    showOperationDialog = false
                }
            )
        }
        if (showDividendDialog) {
            DividendDialog(
                onDismiss = { showDividendDialog = false },
                onSave = { ticker, amount, date, status ->
                    viewModel.addDividend(ticker, amount, date, status)
                    showDividendDialog = false
                }
            )
        }
        quoteTarget?.let { ticker ->
            QuoteDialog(
                ticker = ticker,
                onDismiss = { quoteTarget = null },
                onSave = { price ->
                    viewModel.updatePrice(ticker, price)
                    quoteTarget = null
                }
            )
        }
    }
}

@Composable
private fun DashboardScreen(snapshot: PortfolioSnapshot) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        item {
            Text("Sua carteira, no seu celular.", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
            Text("Seus registros ficam salvos localmente.", color = WalletMuted)
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                MetricCard("Total investido", money(snapshot.investedTotal), Modifier.weight(1f))
                MetricCard(
                    "Valor cotado",
                    if (snapshot.quotedAssetsCount == 0) "Sem cotações" else money(snapshot.quotedTotal),
                    Modifier.weight(1f)
                )
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                MetricCard("Proventos recebidos", money(snapshot.receivedDividends), Modifier.weight(1f))
                MetricCard("A receber", money(snapshot.upcomingDividends), Modifier.weight(1f))
            }
        }
        item {
            SectionHeader("Posições")
        }
        if (snapshot.positions.isEmpty()) {
            item { EmptyCard("Sua carteira está vazia", "Adicione uma compra para começar a registrar seus investimentos.") }
        } else {
            items(snapshot.positions.take(6), key = { it.asset.ticker }) { position ->
                AssetSummaryCard(position)
            }
        }
        item {
            Text(
                "Os valores de mercado só aparecem quando uma cotação é cadastrada. Sem cotação, o aplicativo mantém o custo de aquisição e não inventa preços.",
                color = WalletMuted,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(top = 4.dp)
            )
        }
    }
}

@Composable
private fun AssetScreen(snapshot: PortfolioSnapshot, onQuote: (String) -> Unit) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        item { SectionHeader("Meus ativos") }
        item { Text("Cadastre compras ou vendas pelo botão +. A cotação pode ser informada manualmente nesta primeira etapa.", color = WalletMuted) }
        if (snapshot.positions.isEmpty()) {
            item { EmptyCard("Nenhum ativo cadastrado", "Seus ativos aparecerão aqui depois do primeiro lançamento.") }
        } else {
            items(snapshot.positions, key = { it.asset.ticker }) { position ->
                AssetSummaryCard(position, onQuote = { onQuote(position.asset.ticker) })
            }
        }
    }
}

@Composable
private fun AssetSummaryCard(position: PortfolioPosition, onQuote: (() -> Unit)? = null) {
    Card(
        colors = CardDefaults.cardColors(containerColor = WalletSurface),
        shape = RoundedCornerShape(18.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(position.asset.ticker, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.titleMedium)
                    Text(typeLabel(position.asset.assetType) + " · " + position.asset.name, color = WalletMuted, style = MaterialTheme.typography.bodySmall)
                }
                Text(money(position.currentValue ?: position.investedValue), fontWeight = FontWeight.Bold)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                SmallMetric("Quantidade", quantity(position.quantity))
                SmallMetric("Preço médio", money(position.averagePrice))
                SmallMetric("Investido", money(position.investedValue))
            }
            if (position.currentValue != null && position.profitLoss != null) {
                Text(
                    "Resultado: " + money(position.profitLoss),
                    color = if (position.profitLoss >= 0.0) WalletMint else WalletRed,
                    style = MaterialTheme.typography.labelMedium
                )
            } else {
                Text("Cotação não cadastrada", color = WalletMuted, style = MaterialTheme.typography.labelSmall)
            }
            if (onQuote != null) {
                OutlinedButton(onClick = onQuote, modifier = Modifier.fillMaxWidth()) {
                    Text("Definir cotação")
                }
            }
        }
    }
}

@Composable
private fun OperationScreen(operations: List<OperationEntity>, onDelete: (Long) -> Unit) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        item { SectionHeader("Lançamentos") }
        item { Text("Compras e vendas são registradas no banco local.", color = WalletMuted) }
        if (operations.isEmpty()) {
            item { EmptyCard("Sem lançamentos", "Toque no botão + para incluir uma compra ou venda.") }
        } else {
            items(operations, key = { it.id }) { operation ->
                Card(colors = CardDefaults.cardColors(containerColor = WalletSurface)) {
                    Row(
                        Modifier.fillMaxWidth().padding(14.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Text(operation.ticker + " · " + if (operation.side == "compra") "Compra" else "Venda", fontWeight = FontWeight.SemiBold)
                            Text(quantity(operation.quantity) + " × " + money(operation.unitPrice), color = WalletMuted, style = MaterialTheme.typography.bodySmall)
                            Text(operation.operationDate + " · " + if (operation.status == "agendada") "Agendada" else "Executada", color = WalletMuted, style = MaterialTheme.typography.labelSmall)
                        }
                        Text(money(operation.quantity * operation.unitPrice), fontWeight = FontWeight.Bold)
                        IconButton(onClick = { onDelete(operation.id) }) {
                            Icon(Icons.Filled.Delete, contentDescription = "Excluir lançamento", tint = WalletRed)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun DividendScreen(dividends: List<DividendEntity>) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        item { SectionHeader("Proventos") }
        item { Text("Registre recebimentos e pagamentos previstos sem depender de sincronização.", color = WalletMuted) }
        if (dividends.isEmpty()) {
            item { EmptyCard("Sem proventos", "Toque no botão + para adicionar um provento recebido ou futuro.") }
        } else {
            items(dividends, key = { it.id }) { dividend ->
                Card(colors = CardDefaults.cardColors(containerColor = WalletSurface)) {
                    Row(Modifier.fillMaxWidth().padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(dividend.ticker + " · " + dividend.eventType, fontWeight = FontWeight.SemiBold)
                            Text(dividend.paymentDate + " · " + if (dividend.status == "recebido") "Recebido" else "A receber", color = WalletMuted, style = MaterialTheme.typography.bodySmall)
                        }
                        Text(money(dividend.amount), color = if (dividend.status == "recebido") WalletMint else Color.White, fontWeight = FontWeight.Bold)
                    }
                }
            }
        }
    }
}

@Composable
private fun SettingsScreen(assetCount: Int) {
    Column(
        Modifier.fillMaxSize().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        SectionHeader("Armazenamento e privacidade")
        Card(colors = CardDefaults.cardColors(containerColor = WalletSurface)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Banco de dados local", fontWeight = FontWeight.Bold)
                Text("Os ativos, operações e proventos são gravados em SQLite/Room no armazenamento privado deste aplicativo.", color = WalletMuted)
                Text("Nenhum servidor, Docker ou Tailscale é necessário para abrir e editar sua carteira.", color = WalletMint)
                Text("Ativos na carteira: " + assetCount, color = WalletMuted)
            }
        }
        Card(colors = CardDefaults.cardColors(containerColor = WalletSurface)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Próximas etapas", fontWeight = FontWeight.Bold)
                Text("Backup criptografado, importação de planilha B3, cotações online opcionais, PIN local e migração de dados serão adicionados antes de declarar paridade com a edição Connected.", color = WalletMuted)
            }
        }
        Text("Lonely Wallet Native · " + com.lonelywallet.nativeapp.BuildConfig.VERSION_NAME, color = WalletMuted, style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
private fun MetricCard(label: String, value: String, modifier: Modifier = Modifier) {
    Card(
        modifier = modifier,
        colors = CardDefaults.cardColors(containerColor = WalletSurface),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(label, color = WalletMuted, style = MaterialTheme.typography.labelMedium)
            Text(value, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.titleMedium)
        }
    }
}

@Composable
private fun SmallMetric(label: String, value: String) {
    Column {
        Text(label, color = WalletMuted, style = MaterialTheme.typography.labelSmall)
        Text(value, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun SectionHeader(title: String) {
    Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
}

@Composable
private fun EmptyCard(title: String, description: String) {
    Card(colors = CardDefaults.cardColors(containerColor = WalletSurface)) {
        Column(Modifier.fillMaxWidth().padding(20.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(title, fontWeight = FontWeight.Bold)
            Text(description, color = WalletMuted)
        }
    }
}

@Composable
private fun OperationDialog(
    onDismiss: () -> Unit,
    onSave: (String, String, String, String, String, String, String) -> Unit
) {
    var ticker by remember { mutableStateOf("") }
    var name by remember { mutableStateOf("") }
    var assetType by remember { mutableStateOf("acao") }
    var side by remember { mutableStateOf("compra") }
    var quantity by remember { mutableStateOf("") }
    var price by remember { mutableStateOf("") }
    var date by remember { mutableStateOf(LocalDate.now().toString()) }
    var typeMenu by remember { mutableStateOf(false) }
    val typeOptions = listOf("acao", "fii", "etf", "bdr", "internacional", "renda_fixa", "cripto", "stocks", "reit", "tesouro", "fundo", "outros")

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Novo lançamento") },
        text = {
            Column(
                Modifier.fillMaxWidth().height(470.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                OutlinedTextField(ticker, { ticker = it.uppercase() }, label = { Text("Ticker") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(name, { name = it }, label = { Text("Nome do ativo (opcional)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                Box {
                    OutlinedButton(onClick = { typeMenu = true }) { Text("Tipo: " + typeLabel(assetType)) }
                    DropdownMenu(expanded = typeMenu, onDismissRequest = { typeMenu = false }) {
                        typeOptions.forEach { option ->
                            DropdownMenuItem(text = { Text(typeLabel(option)) }, onClick = { assetType = option; typeMenu = false })
                        }
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = side == "compra", onClick = { side = "compra" }, label = { Text("Compra") })
                    FilterChip(selected = side == "venda", onClick = { side = "venda" }, label = { Text("Venda") })
                }
                OutlinedTextField(quantity, { quantity = it }, label = { Text("Quantidade") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(price, { price = it }, label = { Text("Preço unitário (R$)") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(date, { date = it }, label = { Text("Data (AAAA-MM-DD)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = {
            TextButton(onClick = { onSave(ticker, name, assetType, side, quantity, price, date) }) { Text("Salvar") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } }
    )
}

@Composable
private fun DividendDialog(
    onDismiss: () -> Unit,
    onSave: (String, String, String, String) -> Unit
) {
    var ticker by remember { mutableStateOf("") }
    var amount by remember { mutableStateOf("") }
    var date by remember { mutableStateOf(LocalDate.now().toString()) }
    var status by remember { mutableStateOf("recebido") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Novo provento") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(ticker, { ticker = it.uppercase() }, label = { Text("Ticker") }, singleLine = true)
                OutlinedTextField(amount, { amount = it }, label = { Text("Valor total (R$)") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true)
                OutlinedTextField(date, { date = it }, label = { Text("Data (AAAA-MM-DD)") }, singleLine = true)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = status == "recebido", onClick = { status = "recebido" }, label = { Text("Recebido") })
                    FilterChip(selected = status == "a_receber", onClick = { status = "a_receber" }, label = { Text("A receber") })
                }
            }
        },
        confirmButton = { TextButton(onClick = { onSave(ticker, amount, date, status) }) { Text("Salvar") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } }
    )
}

@Composable
private fun QuoteDialog(ticker: String, onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var price by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Cotação de " + ticker) },
        text = {
            OutlinedTextField(
                value = price,
                onValueChange = { price = it },
                label = { Text("Preço atual (R$)") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                singleLine = true
            )
        },
        confirmButton = { TextButton(onClick = { onSave(price) }) { Text("Salvar") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } }
    )
}

private fun money(value: Double): String =
    NumberFormat.getCurrencyInstance(Locale("pt", "BR")).format(value)

private fun quantity(value: Double): String =
    java.text.DecimalFormat("#,##0.########").format(value)

private fun typeLabel(value: String): String = when (value) {
    "acao" -> "Ações"
    "fii" -> "FIIs"
    "etf" -> "ETFs"
    "bdr" -> "BDRs"
    "internacional" -> "Exterior"
    "renda_fixa" -> "Renda Fixa"
    "cripto" -> "Criptomoedas"
    "stocks" -> "Stocks"
    "reit" -> "REITs"
    "tesouro" -> "Tesouro"
    "fundo" -> "Fundos"
    else -> "Outros"
}
