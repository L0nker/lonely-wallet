package com.lonelywallet.nativeapp.domain

data class LedgerOperation(
    val id: Long,
    val side: String,
    val quantity: Double,
    val unitPrice: Double,
    val operationDate: String,
    val status: String
)

data class PositionBalance(
    val quantity: Double,
    val averagePrice: Double,
    val investedValue: Double
)

object PortfolioCalculator {
    fun calculate(operations: List<LedgerOperation>, includeScheduled: Boolean = false): PositionBalance {
        var quantity = 0.0
        var cost = 0.0
        val ordered = operations
            .filter { it.status == "executada" || (includeScheduled && it.status == "agendada") }
            .sortedWith(compareBy<LedgerOperation> { it.operationDate }.thenBy { it.id })

        ordered.forEach { operation ->
            require(operation.quantity.isFinite() && operation.quantity > 0.0) {
                "A quantidade da operação é inválida."
            }
            require(operation.unitPrice.isFinite() && operation.unitPrice >= 0.0) {
                "O preço da operação é inválido."
            }
            when (operation.side) {
                "compra" -> {
                    quantity += operation.quantity
                    cost += operation.quantity * operation.unitPrice
                }
                "venda" -> {
                    require(quantity + 1e-8 >= operation.quantity) {
                        "A venda excede a quantidade disponível na data informada."
                    }
                    val average = if (quantity > 0.0) cost / quantity else 0.0
                    quantity = (quantity - operation.quantity).coerceAtLeast(0.0)
                    cost = (cost - average * operation.quantity).coerceAtLeast(0.0)
                }
                else -> throw IllegalArgumentException("Tipo de operação desconhecido.")
            }
        }

        val average = if (quantity > 1e-8) cost / quantity else 0.0
        return PositionBalance(
            quantity = quantity,
            averagePrice = average,
            investedValue = if (quantity > 1e-8) cost else 0.0
        )
    }
}
