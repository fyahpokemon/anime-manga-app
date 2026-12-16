package com.example.mangatoanime.ui.account

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material.icons.filled.Dns
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.example.mangatoanime.data.ServerConfig
import com.example.mangatoanime.data.auth.SessionManager
import com.example.mangatoanime.data.userMessage
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

data class AccountForm(
    val register: Boolean = true,
    val email: String = "",
    val password: String = "",
    val busy: Boolean = false,
    val error: String? = null,
    val done: String? = null,
)

@HiltViewModel
class AccountViewModel @Inject constructor(
    private val session: SessionManager,
    server: ServerConfig,
) : ViewModel() {
    val user = session.user
    val serverUrl = server.url
    private val _form = MutableStateFlow(AccountForm())
    val form = _form.asStateFlow()

    fun setMode(register: Boolean) = _form.update { it.copy(register = register, error = null) }
    fun setEmail(v: String) = _form.update { it.copy(email = v, error = null) }
    fun setPassword(v: String) = _form.update { it.copy(password = v, error = null) }

    fun submit() {
        val f = _form.value
        when {
            !f.email.contains('@') -> { _form.update { it.copy(error = "Escribe un email válido") }; return }
            f.register && f.password.length < 8 -> {
                _form.update { it.copy(error = "La contraseña debe tener al menos 8 caracteres") }; return
            }
        }
        viewModelScope.launch {
            _form.update { it.copy(busy = true, error = null) }
            runCatching {
                if (f.register) session.register(f.email, f.password) else session.login(f.email, f.password)
            }.onSuccess {
                _form.value = AccountForm(done = if (f.register) "Cuenta creada" else "Sesión iniciada")
            }.onFailure { e ->
                _form.update { it.copy(busy = false, error = e.userMessage()) }
            }
        }
    }

    fun logout() {
        viewModelScope.launch {
            _form.update { it.copy(busy = true) }
            session.logout()
            _form.value = AccountForm(done = "Sesión cerrada")
        }
    }

    fun doneShown() = _form.update { it.copy(done = null) }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AccountScreen(onBack: () -> Unit, onServer: () -> Unit, vm: AccountViewModel = hiltViewModel()) {
    val user by vm.user.collectAsStateWithLifecycle()
    val form by vm.form.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    var confirmLogout by remember { mutableStateOf(false) }

    LaunchedEffect(form.done) { form.done?.let { snackbar.showSnackbar(it); vm.doneShown() } }

    Scaffold(
        topBar = {
            TopAppBar(title = { Text("Cuenta") },
                navigationIcon = { IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Volver") } })
        },
        snackbarHost = { SnackbarHost(snackbar) },
    ) { pad ->
        Column(
            Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).imePadding().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            ListItem(
                headlineContent = { Text("Servidor") },
                supportingContent = { Text(vm.serverUrl.collectAsStateWithLifecycle().value.removeSuffix("/")) },
                leadingContent = { Icon(Icons.Default.Dns, null) },
                trailingContent = { TextButton(onServer) { Text("Cambiar") } },
            )
            HorizontalDivider()
            val u = user
            if (u != null && !u.guest) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.AccountCircle, null, Modifier.size(48.dp), tint = MaterialTheme.colorScheme.primary)
                    Spacer(Modifier.width(12.dp))
                    Column {
                        Text(u.email.orEmpty(), style = MaterialTheme.typography.titleMedium)
                        Text("Tus episodios se guardan en tu cuenta y los verás en cualquier dispositivo.",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                OutlinedButton({ confirmLogout = true }, Modifier.fillMaxWidth(), enabled = !form.busy) {
                    Text("Cerrar sesión")
                }
            } else {
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)) {
                    Text(
                        "Estás usando la app como invitado. Crea una cuenta para no perder tus episodios " +
                            "si cambias de móvil y para verlos en otros dispositivos.",
                        Modifier.padding(16.dp), color = MaterialTheme.colorScheme.onPrimaryContainer,
                    )
                }
                SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                    SegmentedButton(form.register, { vm.setMode(true) }, SegmentedButtonDefaults.itemShape(0, 2)) {
                        Text("Crear cuenta")
                    }
                    SegmentedButton(!form.register, { vm.setMode(false) }, SegmentedButtonDefaults.itemShape(1, 2)) {
                        Text("Iniciar sesión")
                    }
                }
                CredentialsForm(form, vm)
                Text(
                    if (form.register) "Tus episodios actuales se quedan en la cuenta nueva."
                    else "Los episodios que hayas creado como invitado pasarán a esa cuenta.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }

    if (confirmLogout) {
        AlertDialog(
            onDismissRequest = { confirmLogout = false },
            title = { Text("¿Cerrar sesión?") },
            text = { Text("Se quitarán de este dispositivo tus episodios y descargas. Seguirán en tu cuenta.") },
            confirmButton = { TextButton({ confirmLogout = false; vm.logout() }) { Text("Cerrar sesión") } },
            dismissButton = { TextButton({ confirmLogout = false }) { Text("Cancelar") } },
        )
    }
}

@Composable
private fun CredentialsForm(form: AccountForm, vm: AccountViewModel) {
    var show by remember { mutableStateOf(false) }
    OutlinedTextField(
        form.email, vm::setEmail, Modifier.fillMaxWidth(),
        label = { Text("Email") }, singleLine = true, enabled = !form.busy,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
    )
    OutlinedTextField(
        form.password, vm::setPassword, Modifier.fillMaxWidth(),
        label = { Text("Contraseña") }, singleLine = true, enabled = !form.busy,
        supportingText = { if (form.register) Text("Mínimo 8 caracteres") },
        visualTransformation = if (show) VisualTransformation.None else PasswordVisualTransformation(),
        trailingIcon = {
            IconButton({ show = !show }) {
                Icon(if (show) Icons.Default.VisibilityOff else Icons.Default.Visibility,
                    if (show) "Ocultar contraseña" else "Mostrar contraseña")
            }
        },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { vm.submit() }),
    )
    form.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
    Button(vm::submit, Modifier.fillMaxWidth(), enabled = !form.busy) {
        if (form.busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
        else Text(if (form.register) "Crear cuenta" else "Iniciar sesión")
    }
}
