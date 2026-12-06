package com.lonelywallet.nativeapp.data

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "assets")
data class AssetEntity(
    @PrimaryKey val ticker: String,
    val name: String,
    val assetType: String,
    val currentPrice: Double? = null,
    val priceUpdatedAt: Long? = null
)

@Entity(tableName = "operations")
data class OperationEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val ticker: String,
    val assetType: String,
    val side: String,
    val quantity: Double,
    val unitPrice: Double,
    val fees: Double = 0.0,
    val operationDate: String,
    val status: String = "executada"
)

@Entity(tableName = "dividends")
data class DividendEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val ticker: String,
    val amount: Double,
    val paymentDate: String,
    val status: String,
    val eventType: String = "Provento"
)
