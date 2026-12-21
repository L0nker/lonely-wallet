'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');

const auth = fs.readFileSync('app/templates/auth.html', 'utf8');
const java = fs.readFileSync('android-standalone/app/src/main/java/com/lonelywallet/standalone/MainActivity.java', 'utf8');
const gradle = fs.readFileSync('android-standalone/app/build.gradle', 'utf8');
const manifest = fs.readFileSync('android-standalone/app/src/main/AndroidManifest.xml', 'utf8');

assert.match(auth, /id="saveAccessWrap"[^>]*hidden/);
assert.match(auth, /Salvar acesso neste aparelho e permitir entrada com biometria/);
assert.match(auth, /id="biometricLoginButton"[^>]*hidden/);
assert.match(auth, /window.LonelyWallet.isBiometricAvailable()/);
assert.match(auth, /window\\.LonelyWallet\\.saveCredentials\\(username,value\\)/);
assert.match(auth, /window.LonelyWallet.authenticateWithBiometrics()/);
assert.match(auth, /onLonelyWalletBiometricLogin=/);
assert.match(auth, /clearSavedCredentials()/);

assert.match(java, /extends FragmentActivity/);
assert.match(java, /BiometricPrompt/);
assert.match(java, /AndroidKeyStore/);
assert.match(java, /AES\/GCM\/NoPadding/);
assert.match(java, /setUserAuthenticationRequired\(true\)/);
assert.match(java, /setUserAuthenticationParameters\(0, KeyProperties.AUTH_BIOMETRIC_STRONG\)/);
assert.match(java, /setUserAuthenticationValidityDurationSeconds\(-1\)/);
assert.match(java, /@JavascriptInterface\s+public void saveCredentials/);
assert.match(java, /@JavascriptInterface\s+public void authenticateWithBiometrics/);
assert.doesNotMatch(java, /putString\(["']pin["']/i, 'PIN must not be persisted in plaintext preferences');
assert.match(gradle, /androidx.biometric:biometric:1.1.0/);
assert.match(manifest, /android.permission.USE_BIOMETRIC/);

console.log('FullAndroid biometric credential protection checks passed.');
