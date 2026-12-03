package com.fitroom.ai.ui.screens

import android.util.Patterns
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.fitroom.ai.BuildConfig
import com.fitroom.ai.R
import com.fitroom.ai.ui.components.FormField

@Composable
fun LoginScreen(onRegisterClick: () -> Unit, onDemoClick: () -> Unit) {
    var email by rememberSaveable { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var submitted by remember { mutableStateOf(false) }
    var notice by remember { mutableStateOf<Int?>(null) }
    val focus = LocalFocusManager.current
    val validEmail = Patterns.EMAIL_ADDRESS.matcher(email.trim()).matches()
    fun submit() {
        submitted = true
        if (validEmail && password.isNotEmpty()) {
            focus.clearFocus()
            notice = R.string.login_pending
        }
    }

    Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            modifier = Modifier.safeDrawingPadding().imePadding()
                .verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Text(stringResource(R.string.app_name), style = MaterialTheme.typography.displaySmall,
                color = MaterialTheme.colorScheme.primary)
            Text(stringResource(R.string.login_subtitle), textAlign = TextAlign.Center,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Surface(
                modifier = Modifier.padding(top = 12.dp).widthIn(max = 440.dp).fillMaxWidth(),
                shape = MaterialTheme.shapes.extraLarge
            ) {
                Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    FormField(
                        label = stringResource(R.string.email), value = email,
                        onValueChange = { email = it },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
                        error = if (submitted && !validEmail) stringResource(R.string.invalid_email) else null
                    )
                    FormField(
                        label = stringResource(R.string.password), value = password,
                        onValueChange = { password = it },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                        keyboardActions = KeyboardActions(onDone = { submit() }),
                        visualTransformation = PasswordVisualTransformation(),
                        error = if (submitted && password.isEmpty()) stringResource(R.string.empty_password) else null
                    )
                    Button(onClick = ::submit, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                        Text(stringResource(R.string.sign_in))
                    }
                }
            }
            TextButton(onClick = {
                focus.clearFocus()
                onRegisterClick()
            }) { Text(stringResource(R.string.register)) }
            if (BuildConfig.DEBUG) {
                OutlinedButton(
                    onClick = {
                        focus.clearFocus()
                        onDemoClick()
                    },
                    modifier = Modifier.widthIn(max = 440.dp).fillMaxWidth().heightIn(min = 52.dp),
                    shape = MaterialTheme.shapes.medium
                ) { Text(stringResource(R.string.continue_demo)) }
            }
        }
    }
    notice?.let { message ->
        AlertDialog(
            onDismissRequest = { notice = null }, text = { Text(stringResource(message)) },
            confirmButton = {
                TextButton(onClick = { notice = null }) { Text(stringResource(android.R.string.ok)) }
            }
        )
    }
}
