package com.lonelywallet.nativeapp.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.room.withTransaction
import com.lonelywallet.nativeapp.data.AssetEntity
import com.lonelywallet.nativeapp.data.DividendEntity
import com.lonelywallet.nativeapp.data.OperationEntity
import com.lonelywallet.nativeapp.data.WalletDatabase
import com.lonelywallet.nativeapp.domain.LedgerOperation
import com.lonelywallet.nativeapp.domain.PortfolioCalculator
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import java.time.LocalDate

data class PortfolioPosition(
    val asset: AssetEntity,
    val quantity: Double,
    val averagePrice: Double,
    val investedValue: Double,
    val currentValue: Double?,
    val profitLoss: Double?
)

data class PortfolioSnapshot(
    val positions: List<PortfolioPosition> = emptyList(),
    val operations: List<OperationEntity> = emptyList(),
    val dividends: List<DividendEntity> = emptyList(),
    val investedTotal: Double = 0.0,
    val quotedTotal: Double = 0.0,
    val quotedAssetsCount: Int = 0,
    val receivedDividends: Double = 0.0,
    val upcomingDividends: Double = 0.0
)

class WalletViewModel(application: Application) : AndroidViewModel(application) {
    private val database = WalletDatabase.getInstance(application)
    private val dao = database.walletDao()

    val snapshot: StateFlow<PortfolioSnapshot> = combine(
        dao.observeAssets(),
        dao.observeOperations(),
        dao.observeDividends()
    ) { assets, operations, dividends ->
        val positions = assets.mapNotNull { asset ->
            val balance = PortfolioCalculator.calculate(
                operations.filter { it.ticker == asset.ticker }.map {
                    LedgerOperation(it.id, it.side, it.quantity, it.unitPrice, it.operationDate, it.status)
                }
            )
            if (balance.quantity <= 1e-8) return@mapNotNull null
            val currentValue = asset.currentPrice?.takeIf { it > 0.0 }?.times(balance.quantity)
            PortfolioPosition(
                asset = asset,
                quantity = balance.quantity,
                averagePrice = balance.averagePrice,
                investedValue = balance.investedValue,
                currentValue = currentValue,
                profitLoss = currentValue?.minus(balance.investedValue)
            )
        }
        PortfolioSnapshot(
            positions = positions,
            operations = operations,
            dividends = dividends,
            investedTotal = positions.sumOf { it.investedValue },
            quotedTotal = positions.mapNotNull { it.currentValue }.sum(),
            quotedAssetsCount = positions.count { it.currentValue != null },
            receivedDividends = dividends.filter { it.status == "recebido" }.sumOf { it.amount },
            upcomingDividends = dividends.filter { it.status == "a_receber" }.sumOf { it.amount }
        )
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), PortfolioSnapshot())

    val notice: StateFlow<String?> = NoticeState.notice

    fun clearNotice() {
        NoticeState.set(null)
    }

    fun addOperation(
        tickerInput: String,
        nameInput: String,
        assetType: String,
        side: String,
        quantityInput: String,
        priceInput: String,
        dateInput: String
    ) {
        viewModelScope.launch {
            try {
                val ticker = tickerInput.trim().uppercase()
                val name = nameInput.trim().ifBlank { ticker }
                val quantity = quantityInput.replace(",", ".").toDouble()
                val price = priceInput.replace(",", ".").toDouble()
                val date = LocalDate.parse(dateInput.trim())
                require(ticker.matches(Regex("[A-Z0-9.]{2,20}"))) { "Informe um ticker válido." }
                require(quantity.isFinite() && quantity > 0.0) { "Informe uma quantidade maior que zero." }
                require(price.isFinite() && price >= 0.0) { "Informe um preço válido." }

                database.withTransaction {
                    val oldAsset = dao.findAsset(ticker)
                    dao.saveAsset(oldAsset ?: AssetEntity(ticker, name, assetType))
                    val oldOps = dao.operationsForTicker(ticker)
                    val status = if (date <= LocalDate.now()) "executada" else "agendada"
                    val candidate = OperationEntity(
                        ticker = ticker,
                        assetType = assetType,
                        side = side,
                        quantity = quantity,
                        unitPrice = price,
                        operationDate = date.toString(),
                        status = status
                    )
                    val ledger = oldOps.map {
                        LedgerOperation(it.id, it.side, it.quantity, it.unitPrice, it.operationDate, it.status)
                    } + LedgerOperation(Long.MAX_VALUE, side, quantity, price, date.toString(), status)
                    PortfolioCalculator.calculate(ledger, includeScheduled = true)
                    dao.insertOperation(candidate)
                }
                NoticeState.set("Lançamento salvo neste aparelho.")
            } catch (error: Exception) {
                NoticeState.set(error.message ?: "Não foi possível salvar a operação.")
            }
        }
    }

    fun addDividend(
        tickerInput: String,
        amountInput: String,
        dateInput: String,
        status: String
    ) {
        viewModelScope.launch {
            try {
                val ticker = tickerInput.trim().uppercase()
                val amount = amountInput.replace(",", ".").toDouble()
                val date = LocalDate.parse(dateInput.trim())
                require(dao.findAsset(ticker) != null) { "Cadastre o ativo com uma compra antes de lançar o provento." }
                require(amount.isFinite() && amount > 0.0) { "Informe um valor maior que zero." }
                dao.insertDividend(
                    DividendEntity(
                        ticker = ticker,
                        amount = amount,
                        paymentDate = date.toString(),
                        status = status
                    )
                )
                NoticeState.set("Provento salvo neste aparelho.")
            } catch (error: Exception) {
                NoticeState.set(error.message ?: "Não foi possível salvar o provento.")
            }
        }
    }

    fun updatePrice(ticker: String, priceInput: String) {
        viewModelScope.launch {
            try {
                val price = priceInput.replace(",", ".").toDouble()
                require(price.isFinite() && price > 0.0) { "Informe uma cotação maior que zero." }
                dao.updateAssetPrice(ticker, price, System.currentTimeMillis())
                NoticeState.set("Cotação local atualizada.")
            } catch (error: Exception) {
                NoticeState.set(error.message ?: "Não foi possível atualizar a cotação.")
            }
        }
    }

    fun deleteOperation(id: Long) {
        viewModelScope.launch {
            try {
                database.withTransaction { dao.deleteOperation(id) }
                NoticeState.set("Lançamento removido.")
            } catch (error: Exception) {
                NoticeState.set(error.message ?: "Não foi possível remover o lançamento.")
            }
        }
    }

    private object NoticeState {
        private val mutable = kotlinx.coroutines.flow.MutableStateFlow<String?>(null)
        val notice: StateFlow<String?> = mutable
        fun set(value: String?) { mutable.value = value }
    }
}
