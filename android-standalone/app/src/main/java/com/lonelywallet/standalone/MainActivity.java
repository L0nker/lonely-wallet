package com.lonelywallet.standalone;

import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.FragmentActivity;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

public class MainActivity extends FragmentActivity {
    private static final int PICK_UPLOAD = 1, PICK_RESTORE = 2, SAVE_FILE = 3;

    // Guarda o Blob de cada URL para que "baixar arquivo" funcione dentro do WebView.
    private static final String DOWNLOAD_SHIM =
        "(function(){if(window.__lw)return;window.__lw=1;var m={};var c=URL.createObjectURL;"
        + "URL.createObjectURL=function(b){var u=c.call(URL,b);m[u]=b;return u};"
        + "var k=HTMLAnchorElement.prototype.click;HTMLAnchorElement.prototype.click=function(){"
        + "var b=m[this.href];if(this.download&&b){var n=this.download,r=new FileReader();"
        + "r.onload=function(){LonelyWallet.saveFile(n,String(r.result).split(',')[1]||'')};"
        + "r.readAsDataURL(b);return}return k.call(this)}})();";

    private WebView web;
    private int port;
    private ValueCallback<Uri[]> upload;
    private File pendingSave;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.addJavascriptInterface(new Bridge(), "LonelyWallet");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if ("127.0.0.1".equals(url.getHost()) && url.getPort() == port) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, url));
                } catch (Exception e) {
                    toast("Não foi possível abrir o link.");
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                view.evaluateJavascript(DOWNLOAD_SHIM, null);
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (upload != null) upload.onReceiveValue(null);
                upload = callback;
                pick(PICK_UPLOAD);
                return true;
            }
        });
        setContentView(web);
        web.loadData("<body style='background:%230f1117;color:%23eee;font-family:sans-serif;"
            + "text-align:center;padding-top:40vh'>Abrindo a carteira...</body>",
            "text/html", "utf-8");

        new Thread(() -> {
            try {
                File restore = new File(getFilesDir(), "restore.zip");
                String result = Python.getInstance().getModule("lw_android")
                    .callAttr("start", getFilesDir().getAbsolutePath(), restore.getAbsolutePath())
                    .toString();
                String[] parts = result.split("\\|", 2);
                port = Integer.parseInt(parts[0]);
                runOnUiThread(() -> {
                    web.loadUrl("http://127.0.0.1:" + port + "/");
                    if (parts.length > 1 && !parts[1].isEmpty()) toast(parts[1]);
                });
            } catch (Exception e) {
                runOnUiThread(() -> new AlertDialog.Builder(this)
                    .setTitle("Falha ao iniciar").setMessage(String.valueOf(e.getMessage()))
                    .setPositiveButton("Fechar", (d, w) -> finish()).show());
            }
        }).start();
    }

    private void pick(int code) {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("*/*");
        startActivityForResult(intent, code);
    }

    private void askWhereToSave(String name, File source) {
        pendingSave = source;
        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("application/octet-stream");
        intent.putExtra(Intent.EXTRA_TITLE, name);
        startActivityForResult(intent, SAVE_FILE);
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        Uri uri = result == RESULT_OK && data != null ? data.getData() : null;
        if (code == PICK_UPLOAD) {
            if (upload != null) upload.onReceiveValue(uri == null ? null : new Uri[]{uri});
            upload = null;
        } else if (uri != null && code == SAVE_FILE && pendingSave != null) {
            try (InputStream in = new FileInputStream(pendingSave);
                 OutputStream out = getContentResolver().openOutputStream(uri, "w")) {
                copy(in, out);
                toast("Arquivo salvo.");
            } catch (IOException e) {
                toast("Não foi possível salvar o arquivo.");
            }
            pendingSave.delete();
        } else if (uri != null && code == PICK_RESTORE) {
            File part = new File(getFilesDir(), "restore.part");
            try (InputStream in = getContentResolver().openInputStream(uri);
                 OutputStream out = new FileOutputStream(part)) {
                copy(in, out);
            } catch (IOException e) {
                toast("Não foi possível ler o backup.");
                return;
            }
            new AlertDialog.Builder(this)
                .setTitle("Restaurar backup")
                .setMessage("Os dados atuais deste aparelho serão substituídos. Continuar?")
                .setNegativeButton("Cancelar", (d, w) -> part.delete())
                .setPositiveButton("Restaurar", (d, w) -> {
                    if (part.renameTo(new File(getFilesDir(), "restore.zip"))) restartApp();
                })
                .show();
        }
    }

    private static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buffer = new byte[65536];
        for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
    }

    private void restartApp() {
        Intent intent = getPackageManager().getLaunchIntentForPackage(getPackageName());
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        startActivity(intent);
        Runtime.getRuntime().exit(0);
    }

    private void toast(String text) {
        Toast.makeText(this, text, Toast.LENGTH_LONG).show();
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else moveTaskToBack(true);
    }

    private static final String CREDENTIAL_PREFS = "lw_biometric_credentials_v1";
    private static final String CREDENTIAL_KEY_ALIAS = "lonely_wallet_biometric_login_v1";
    private static final int STRONG_BIOMETRIC = BiometricManager.Authenticators.BIOMETRIC_STRONG;

    private SharedPreferences credentialPrefs() {
        return getSharedPreferences(CREDENTIAL_PREFS, MODE_PRIVATE);
    }

    private boolean biometricAvailable() {
        return BiometricManager.from(this).canAuthenticate(STRONG_BIOMETRIC)
            == BiometricManager.BIOMETRIC_SUCCESS;
    }

    private SecretKey credentialKey() throws Exception {
        KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
        keyStore.load(null);
        if (!keyStore.containsAlias(CREDENTIAL_KEY_ALIAS)) {
            KeyGenerator generator = KeyGenerator.getInstance(
                KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            KeyGenParameterSpec.Builder spec = new KeyGenParameterSpec.Builder(
                CREDENTIAL_KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .setUserAuthenticationRequired(true)
                .setInvalidatedByBiometricEnrollment(true);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                spec.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG);
            } else {
                spec.setUserAuthenticationValidityDurationSeconds(-1);
            }
            generator.init(spec.build());
            generator.generateKey();
        }
        return (SecretKey) keyStore.getKey(CREDENTIAL_KEY_ALIAS, null);
    }

    private Cipher credentialCipher(int mode, byte[] iv) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        SecretKey key = credentialKey();
        if (mode == Cipher.DECRYPT_MODE) {
            cipher.init(mode, key, new GCMParameterSpec(128, iv));
        } else {
            cipher.init(mode, key);
        }
        return cipher;
    }

    private BiometricPrompt.PromptInfo biometricPromptInfo(String title) {
        return new BiometricPrompt.PromptInfo.Builder()
            .setTitle(title)
            .setSubtitle("Use sua biometria cadastrada neste aparelho.")
            .setNegativeButtonText("Cancelar")
            .setAllowedAuthenticators(STRONG_BIOMETRIC)
            .build();
    }

    private void clearCredentialStore() {
        credentialPrefs().edit().clear().apply();
        try {
            KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
            keyStore.load(null);
            if (keyStore.containsAlias(CREDENTIAL_KEY_ALIAS)) keyStore.deleteEntry(CREDENTIAL_KEY_ALIAS);
        } catch (Exception ignored) {
            // A ausência da chave é segura: os dados cifrados deixam de ser utilizáveis.
        }
    }

    private void saveCredentialsWithBiometric(String username, String pin) {
        if (!biometricAvailable()) {
            toast("Cadastre uma biometria forte nas configurações do Android antes de salvar o acesso.");
            return;
        }
        clearCredentialStore();
        try {
            Cipher cipher = credentialCipher(Cipher.ENCRYPT_MODE, null);
            BiometricPrompt prompt = new BiometricPrompt(this,
                ContextCompat.getMainExecutor(this),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                        super.onAuthenticationSucceeded(result);
                        try {
                            JSONObject payload = new JSONObject();
                            payload.put("username", username);
                            payload.put("pin", pin);
                            Cipher authenticated = result.getCryptoObject().getCipher();
                            byte[] encrypted = authenticated.doFinal(
                                payload.toString().getBytes(StandardCharsets.UTF_8));
                            credentialPrefs().edit()
                                .putString("iv", Base64.encodeToString(authenticated.getIV(), Base64.NO_WRAP))
                                .putString("ciphertext", Base64.encodeToString(encrypted, Base64.NO_WRAP))
                                .apply();
                            toast("Acesso biométrico ativado neste aparelho.");
                        } catch (Exception error) {
                            clearCredentialStore();
                            toast("Não foi possível proteger as credenciais.");
                        }
                    }

                    @Override
                    public void onAuthenticationError(int errorCode, CharSequence errString) {
                        super.onAuthenticationError(errorCode, errString);
                        if (errorCode != BiometricPrompt.ERROR_USER_CANCELED
                            && errorCode != BiometricPrompt.ERROR_NEGATIVE_BUTTON) {
                            toast("A biometria não foi concluída. Você continuará usando o PIN.");
                        }
                    }
                });
            prompt.authenticate(biometricPromptInfo("Ativar entrada biométrica"),
                new BiometricPrompt.CryptoObject(cipher));
        } catch (Exception error) {
            clearCredentialStore();
            toast("Não foi possível preparar o acesso biométrico. Confira o bloqueio de tela do aparelho.");
        }
    }

    private void authenticateWithBiometrics() {
        if (!biometricAvailable()) {
            toast("A biometria não está disponível. Entre com seu usuário e PIN.");
            return;
        }
        SharedPreferences prefs = credentialPrefs();
        String ivText = prefs.getString("iv", "");
        String ciphertextText = prefs.getString("ciphertext", "");
        if (ivText.isEmpty() || ciphertextText.isEmpty()) {
            toast("Nenhum acesso biométrico foi salvo neste aparelho.");
            return;
        }
        try {
            byte[] iv = Base64.decode(ivText, Base64.NO_WRAP);
            byte[] encrypted = Base64.decode(ciphertextText, Base64.NO_WRAP);
            Cipher cipher = credentialCipher(Cipher.DECRYPT_MODE, iv);
            BiometricPrompt prompt = new BiometricPrompt(this,
                ContextCompat.getMainExecutor(this),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                        super.onAuthenticationSucceeded(result);
                        try {
                            byte[] plaintext = result.getCryptoObject().getCipher().doFinal(encrypted);
                            JSONObject credentials = new JSONObject(new String(plaintext, StandardCharsets.UTF_8));
                            String username = credentials.getString("username");
                            String pin = credentials.getString("pin");
                            if (web == null) throw new IllegalStateException("Tela de acesso indisponível.");
                            String js = "window.onLonelyWalletBiometricLogin&&window.onLonelyWalletBiometricLogin("
                                + JSONObject.quote(username) + "," + JSONObject.quote(pin) + ");";
                            web.post(() -> web.evaluateJavascript(js, null));
                        } catch (Exception error) {
                            clearCredentialStore();
                            toast("As credenciais salvas não puderam ser recuperadas. Entre com seu PIN.");
                        }
                    }

                    @Override
                    public void onAuthenticationError(int errorCode, CharSequence errString) {
                        super.onAuthenticationError(errorCode, errString);
                        if (errorCode != BiometricPrompt.ERROR_USER_CANCELED
                            && errorCode != BiometricPrompt.ERROR_NEGATIVE_BUTTON) {
                            toast("Não foi possível validar sua biometria.");
                        }
                    }
                });
            prompt.authenticate(biometricPromptInfo("Entrar no Lonely Wallet"),
                new BiometricPrompt.CryptoObject(cipher));
        } catch (Exception error) {
            clearCredentialStore();
            toast("A biometria salva foi invalidada. Entre com seu usuário e PIN novamente.");
        }
    }

    private class Bridge {
        @JavascriptInterface
        public boolean isBiometricAvailable() {
            return biometricAvailable();
        }

        @JavascriptInterface
        public boolean hasSavedCredentials() {
            return credentialPrefs().contains("ciphertext");
        }

        @JavascriptInterface
        public void saveCredentials(String username, String pin) {
            String safeUsername = username == null ? "" : username.trim();
            String safePin = pin == null ? "" : pin;
            if (safeUsername.length() < 3 || !safePin.matches("[0-9]{6,12}")) {
                runOnUiThread(() -> toast("Credenciais inválidas. Faça login novamente."));
                return;
            }
            runOnUiThread(() -> saveCredentialsWithBiometric(safeUsername, safePin));
        }

        @JavascriptInterface
        public void clearSavedCredentials() {
            runOnUiThread(MainActivity.this::clearCredentialStore);
        }

        @JavascriptInterface
        public void authenticateWithBiometrics() {
            runOnUiThread(MainActivity.this::authenticateWithBiometrics);
        }

        @JavascriptInterface
        public void exportBackup() {
            new Thread(() -> {
                try {
                    File out = new File(getCacheDir(), "backup.zip");
                    PyObject module = Python.getInstance().getModule("lw_android");
                    module.callAttr("export_backup", out.getAbsolutePath());
                    runOnUiThread(() -> askWhereToSave("lonely-wallet-backup.zip", out));
                } catch (Exception e) {
                    runOnUiThread(() -> toast("Falha ao gerar o backup."));
                }
            }).start();
        }

        @JavascriptInterface
        public void restoreBackup() {
            runOnUiThread(() -> pick(PICK_RESTORE));
        }

        @JavascriptInterface
        public void restart() {
            runOnUiThread(MainActivity.this::restartApp);
        }

        @JavascriptInterface
        public void saveFile(String name, String base64) {
            try {
                File out = new File(getCacheDir(), "download.bin");
                try (OutputStream stream = new FileOutputStream(out)) {
                    stream.write(Base64.decode(base64, Base64.DEFAULT));
                }
                runOnUiThread(() -> askWhereToSave(name, out));
            } catch (IOException e) {
                runOnUiThread(() -> toast("Não foi possível preparar o arquivo."));
            }
        }
    }
}
