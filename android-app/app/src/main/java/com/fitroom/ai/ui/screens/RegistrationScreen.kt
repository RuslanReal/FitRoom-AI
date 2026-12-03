package com.fitroom.ai.ui.screens

import android.util.Patterns
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.*
import androidx.compose.ui.unit.dp
import com.fitroom.ai.R
import com.fitroom.ai.ui.components.*
import com.fitroom.ai.ui.theme.*

@Composable
internal fun RegistrationScreen(onBack: () -> Unit) {
    var name by rememberSaveable { mutableStateOf("") }
    var email by rememberSaveable { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var confirmation by remember { mutableStateOf("") }
    var accepted by rememberSaveable { mutableStateOf(false) }
    var submitted by remember { mutableStateOf(false) }
    var pending by remember { mutableStateOf(false) }
    val focus = LocalFocusManager.current
    val emailOk = Patterns.EMAIL_ADDRESS.matcher(email.trim()).matches()
    fun submit() {
        focus.clearFocus()
        submitted = true
        pending = name.isNotBlank() && emailOk && password.length >= 8 && confirmation == password && accepted
    }
    Column(Modifier.fillMaxSize().background(Background).safeDrawingPadding().imePadding()
        .verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp)) {
        Box(Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
            BackButton(onBack)
            ShopText(stringResource(R.string.app_name), 17, true, Primary, Modifier.align(Alignment.Center))
        }
        Gap(40)
        ShopText(stringResource(R.string.create_account), 27, true)
        Gap(6)
        ShopText(stringResource(R.string.join_fitroom), 14, color = TextSecondary)
        Gap(36)
        RegistrationField(R.string.name, R.string.name_hint, name, { name = it },
            invalid = submitted && name.isBlank())
        RegistrationField(R.string.email, R.string.email_hint, email, { email = it }, KeyboardType.Email,
            submitted && !emailOk, R.string.invalid_email)
        RegistrationField(R.string.password, R.string.password_hint, password, { password = it },
            KeyboardType.Password, submitted && password.length < 8)
        RegistrationField(R.string.confirmation, R.string.repeat_password, confirmation, { confirmation = it },
            KeyboardType.Password, submitted && (confirmation.isEmpty() || confirmation != password),
            R.string.password_mismatch, ::submit)
        Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).clip(RoundedCornerShape(12.dp))
            .toggleable(accepted, role = Role.Checkbox) { accepted = it },
            verticalAlignment = Alignment.CenterVertically) {
            Checkbox(accepted, null, Modifier.size(20.dp))
            Spacer(Modifier.width(10.dp))
            ShopText(stringResource(R.string.accept_terms), 13)
        }
        if (submitted && !accepted) ShopText(stringResource(R.string.terms_required), 13, color = MaterialTheme.colorScheme.error)
        Gap(16)
        ShopAction(stringResource(R.string.register), ::submit, 54, 15)
        Gap(12)
        TextButton(onBack, Modifier.align(Alignment.CenterHorizontally)) {
            ShopText(stringResource(R.string.already_registered), 14, color = Primary)
        }
    }
    if (pending) Notice(stringResource(R.string.registration_pending)) { pending = false }
}

@Composable
private fun RegistrationField(labelId: Int, hintId: Int, value: String, update: (String) -> Unit,
                              type: KeyboardType = KeyboardType.Text, invalid: Boolean,
                              errorId: Int = hintId, submit: (() -> Unit)? = null) {
    val label = stringResource(labelId)
    val shape = RoundedCornerShape(12.dp)
    ShopText(label, 14, true)
    Gap(8)
    BasicTextField(value, update, Modifier.fillMaxWidth().semantics { contentDescription = label },
        textStyle = shopStyle(14).copy(color = TextPrimary), singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = type, imeAction = if (submit == null) ImeAction.Next else ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { submit?.invoke() }),
        visualTransformation = if (type == KeyboardType.Password) PasswordVisualTransformation() else VisualTransformation.None,
        decorationBox = { input ->
            Box(Modifier.fillMaxWidth().heightIn(min = 53.dp).background(Color.White, shape)
                .border(1.dp, if (invalid) MaterialTheme.colorScheme.error else Color(0xFFDEDEDE), shape)
                .padding(horizontal = 16.dp), contentAlignment = Alignment.CenterStart) {
                if (value.isEmpty()) ShopText(stringResource(hintId), 14, color = TextSecondary)
                input()
            }
        })
    if (invalid) ShopText(stringResource(errorId), 13, color = MaterialTheme.colorScheme.error)
    Gap(18)
}
