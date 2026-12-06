package com.lonelywallet.nativeapp

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import com.lonelywallet.nativeapp.ui.LonelyWalletNativeApp
import com.lonelywallet.nativeapp.ui.WalletViewModel

class MainActivity : ComponentActivity() {
    private val walletViewModel: WalletViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            LonelyWalletNativeApp(viewModel = walletViewModel)
        }
    }
}
