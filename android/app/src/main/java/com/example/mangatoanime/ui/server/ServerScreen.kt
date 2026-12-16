package com.example.mangatoanime.ui.server

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.ErrorOutline
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.example.mangatoanime.data.ServerConfig
import com.example.mangatoanime.data.auth.SessionManager
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Named

data class ServerUi(
    val input: String = "",
    val testing: Boolean = false,
    val ok: Boolean? = null,
    val message: String? = null,
    val saved: Boolean = false,
)

@HiltViewModel
class ServerViewModel @Inject constructor(
    private val server: ServerConfig,
    private val session: SessionManager,
    @Named("bare") bare: OkHttpClient,
) : ViewModel() {
    private val http = bare.newBuilder().connectTimeout(5, TimeUnit.SECONDS).readTimeout(5, TimeUnit.SECONDS).build()
    val current = server.url
    private val _ui = MutableStateFlow(ServerUi(input = server.url.value.removeSuffix("/")))
    val ui = _ui.asStateFlow()

    fun setInput(v: String) = _ui.update { it.copy(input = v, ok = null, message = null, saved = false) }

    /** Comprueba GET /v1/health y, si responde, guarda la dirección y abre sesión en ese servidor. */
    fun testAndSave() {
        val url = ServerConfig.normalize(_ui.value.input)
        if (url == null) {
            _ui.update { it.copy(ok = false, message = "Escribe una dirección como http://192.168.1.50:8000") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(testing = true, ok = null, message = null) }
            val error = withContext(Dispatchers.IO) { check(url) }
            if (error != null) {
                _ui.update { it.copy(testing = false, ok = false, message = error) }
                return@launch
            }
            session.switchServer(url)
            _ui.update { it.copy(testing = false, ok = true, saved = true, input = url.removeSuffix("/"),
                message = "Conectado. Ya puedes importar capítulos.") }
        }
    }

    private fun check(url: String): String? = try {
        http.newCall(Request.Builder().url(url + "v1/health").build()).execute().use { r ->
            val body = r.body?.string().orEmpty()
            val ok = runCatching { Json.parseToJsonElement(body).jsonObject["ok"]?.jsonPrimitive?.boolean }.getOrNull()
            when {
                !r.isSuccessful -> "Responde, pero no es el servidor de la app (HTTP ${r.code})."
                ok != true -> "Responde, pero no es el servidor de la app."
                else -> null
            }
        }
    } catch (e: IOException) {
        "No hay conexión con $url. Comprueba que el servidor está en marcha, que el móvil está en la misma wifi " +
            "y que el firewall del ordenador permite el puerto."
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ServerScreen(onBack: () -> Unit, vm: ServerViewModel = hiltViewModel()) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val current by vm.current.collectAsStateWithLifecycle()

    Scaffold(topBar = {
        TopAppBar(title = { Text("Servidor") },
            navigationIcon = { IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Volver") } })
    }) { pad ->
        Column(
            Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).imePadding().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text("El servidor es el ordenador que convierte los capítulos en episodios.",
                style = MaterialTheme.typography.bodyMedium)
            Text("Actual: ${current.removeSuffix("/")}", style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            OutlinedTextField(
                ui.input, vm::setInput, Modifier.fillMaxWidth(),
                label = { Text("Dirección del servidor") },
                placeholder = { Text("http://192.168.1.50:8000") },
                singleLine = true, enabled = !ui.testing,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
                keyboardActions = KeyboardActions(onGo = { vm.testAndSave() }),
            )
            Button(vm::testAndSave, Modifier.fillMaxWidth(), enabled = !ui.testing) {
                if (ui.testing) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                else Text("Probar y guardar")
            }
            ui.message?.let { msg ->
                Row(verticalAlignment = Alignment.Top) {
                    Icon(
                        if (ui.ok == true) Icons.Default.CheckCircle else Icons.Default.ErrorOutline, null,
                        tint = if (ui.ok == true) Color(0xFF6FD08C) else MaterialTheme.colorScheme.error,
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(msg)
                }
            }
            HorizontalDivider()
            Text("Cómo usar tu ordenador como servidor", style = MaterialTheme.typography.titleSmall)
            Text(
                "1. En el ordenador, ejecuta «iniciar-servidor» (Windows: doble clic en iniciar-servidor.bat).\n" +
                    "2. Al terminar muestra una dirección como http://192.168.1.50:8000: escríbela arriba.\n" +
                    "3. El móvil tiene que estar conectado a la misma wifi que el ordenador.\n" +
                    "4. En el emulador de Android Studio usa http://10.0.2.2:8000.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text("Al cambiar de servidor se quitan de este móvil los episodios y las descargas del anterior.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
