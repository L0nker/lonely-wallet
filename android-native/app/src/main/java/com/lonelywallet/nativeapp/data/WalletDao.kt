package com.lonelywallet.nativeapp.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Dao
interface WalletDao {
    @Query("SELECT * FROM assets ORDER BY ticker")
    fun observeAssets(): Flow<List<AssetEntity>>

    @Query("SELECT * FROM operations ORDER BY operationDate DESC, id DESC")
    fun observeOperations(): Flow<List<OperationEntity>>

    @Query("SELECT * FROM dividends ORDER BY paymentDate DESC, id DESC")
    fun observeDividends(): Flow<List<DividendEntity>>

    @Query("SELECT * FROM assets WHERE ticker = :ticker LIMIT 1")
    suspend fun findAsset(ticker: String): AssetEntity?

    @Query("SELECT * FROM operations WHERE ticker = :ticker ORDER BY operationDate ASC, id ASC")
    suspend fun operationsForTicker(ticker: String): List<OperationEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun saveAsset(asset: AssetEntity)

    @Insert
    suspend fun insertOperation(operation: OperationEntity): Long

    @Insert
    suspend fun insertDividend(dividend: DividendEntity): Long

    @Query("UPDATE assets SET currentPrice = :price, priceUpdatedAt = :updatedAt WHERE ticker = :ticker")
    suspend fun updateAssetPrice(ticker: String, price: Double, updatedAt: Long)

    @Query("DELETE FROM operations WHERE id = :id")
    suspend fun deleteOperation(id: Long)

    @Query("DELETE FROM dividends WHERE id = :id")
    suspend fun deleteDividend(id: Long)
}
