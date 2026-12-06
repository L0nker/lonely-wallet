package com.lonelywallet.nativeapp.data

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

@Database(
    entities = [AssetEntity::class, OperationEntity::class, DividendEntity::class],
    version = 1,
    exportSchema = false
)
abstract class WalletDatabase : RoomDatabase() {
    abstract fun walletDao(): WalletDao

    companion object {
        @Volatile
        private var instance: WalletDatabase? = null

        fun getInstance(context: Context): WalletDatabase {
            return instance ?: synchronized(this) {
                instance ?: Room.databaseBuilder(
                    context.applicationContext,
                    WalletDatabase::class.java,
                    "lonely-wallet-native.db"
                ).build().also { instance = it }
            }
        }
    }
}
