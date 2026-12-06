package com.lonelywallet.nativeapp.domain

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class PortfolioCalculatorTest {
    @Test
    fun buysAndSalesRecalculateWeightedAverageCost() {
        val result = PortfolioCalculator.calculate(
            listOf(
                LedgerOperation(1, "compra", 10.0, 20.0, "2026-01-01", "executada"),
                LedgerOperation(2, "compra", 10.0, 30.0, "2026-02-01", "executada"),
                LedgerOperation(3, "venda", 5.0, 35.0, "2026-03-01", "executada")
            )
        )
        assertEquals(15.0, result.quantity, 0.000001)
        assertEquals(25.0, result.averagePrice, 0.000001)
        assertEquals(375.0, result.investedValue, 0.000001)
    }

    @Test
    fun scheduledOperationsDoNotAffectCurrentPositionByDefault() {
        val result = PortfolioCalculator.calculate(
            listOf(
                LedgerOperation(1, "compra", 5.0, 10.0, "2026-01-01", "executada"),
                LedgerOperation(2, "compra", 2.0, 12.0, "2026-12-31", "agendada")
            )
        )
        assertEquals(5.0, result.quantity, 0.000001)
    }

    @Test
    fun saleCannotMakeTheLedgerNegative() {
        assertThrows(IllegalArgumentException::class.java) {
            PortfolioCalculator.calculate(
                listOf(
                    LedgerOperation(1, "compra", 2.0, 10.0, "2026-01-01", "executada"),
                    LedgerOperation(2, "venda", 3.0, 11.0, "2026-02-01", "executada")
                )
            )
        }
    }
}
