package com.example.mangatoanime.ui.importer

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.UploadFile
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.work.WorkInfo
import coil.compose.AsyncImage
import com.example.mangatoanime.data.LocalStore
import com.example.mangatoanime.work.WorkScheduler
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch
import java.util.UUID
import javax.inject.Inject

data class ImportState(
    val uris: List<Uri> = emptyList(),
    val stage: String? = null,
    val uploadProgress: Float = 0f,
    val error: String? = null,
    val sourceLanguage: String = "ja",
)

/** La subida vive en WorkManager: el ViewModel solo la encola y observa su WorkInfo. */
@HiltViewModel
class ImportViewModel @Inject constructor(
    private val scheduler: WorkScheduler,
    private val store: LocalStore,
) : ViewModel() {
    private val _state = MutableStateFlow(ImportState(sourceLanguage = store.sourceLanguage))
    val state = _state.asStateFlow()
    private val _projectCreated = Channel<String>(Channel.BUFFERED)
    val projectCreated = _projectCreated.receiveAsFlow()
    private var observing: Job? = null
    private var currentId: UUID? = null

    init { store.activeUploadId?.let { observe(UUID.fromString(it), restored = true) } }   // reengancha a una subida en curso

    fun onPicked(uris: List<Uri>) = _state.update { it.copy(uris = (it.uris + uris).distinct(), error = null) }
    fun clear() = _state.update { ImportState(sourceLanguage = it.sourceLanguage) }

    fun setSourceLanguage(code: String) {
        store.sourceLanguage = code
        _state.update { it.copy(sourceLanguage = code) }
    }

    fun upload() {
        val uris = _state.value.uris.ifEmpty { return }
        val id = scheduler.enqueueUpload(uris, _state.value.sourceLanguage)
        store.activeUploadId = id.toString()
        observe(id)
    }

    fun cancel() { currentId?.let(scheduler::cancelUpload) }

    private fun observe(id: UUID, restored: Boolean = false) {
        currentId = id
        observing?.cancel()
        observing = viewModelScope.launch {
            val infos = scheduler.uploadInfo(id).filterNotNull()
            // Una subida antigua que ya terminó no debe arrastrar al usuario a aquel episodio: está en la biblioteca
            if (restored && infos.first().state.isFinished) {
                store.activeUploadId = null
                return@launch
            }
            infos.collect { info ->
                when (info.state) {
                    WorkInfo.State.ENQUEUED, WorkInfo.State.BLOCKED ->
                        _state.update { it.copy(stage = "En cola (esperando red)…") }
                    WorkInfo.State.RUNNING -> {
                        val done = info.progress.getInt("done", 0)
                        val total = info.progress.getInt("total", 0)
                        _state.update {
                            it.copy(
                                stage = if (total == 0) "Preparando páginas…" else "Subiendo $done de $total páginas…",
                                uploadProgress = if (total > 0) done / total.toFloat() else 0f,
                                error = null,
                            )
                        }
                    }
                    WorkInfo.State.SUCCEEDED -> {
                        store.activeUploadId = null
                        val pid = info.outputData.getString("project_id")
                        _state.value = ImportState(sourceLanguage = _state.value.sourceLanguage)
                        pid?.let { _projectCreated.send(it) }
                    }
                    WorkInfo.State.FAILED -> {
                        store.activeUploadId = null
                        _state.update { it.copy(stage = null, error = info.outputData.getString("error") ?: "Error al subir") }
                    }
                    WorkInfo.State.CANCELLED -> {
                        store.activeUploadId = null
                        _state.update { it.copy(stage = null) }
                    }
                }
            }
        }
    }
}

/** Idioma en que está escrito el texto de los globos (para el OCR y para saber qué doblaje no hay que traducir). */
private val SOURCE_LANGUAGES = listOf(
    "ja" to "Japonés (manga)", "ko" to "Coreano (manhwa)", "zh" to "Chino (manhua)",
    "es" to "Español", "en" to "Inglés", "fr" to "Francés", "it" to "Italiano", "pt" to "Portugués", "de" to "Alemán",
)

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ImportScreen(onProjectCreated: (String) -> Unit, onBack: () -> Unit, vm: ImportViewModel = hiltViewModel()) {
    val state by vm.state.collectAsStateWithLifecycle()
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { vm.onPicked(it) }
    LaunchedEffect(Unit) { vm.projectCreated.collect(onProjectCreated) }

    // CBZ no tiene MIME estándar: se admite octet-stream y se filtra por extensión en PageExtractor
    val mimes = arrayOf("application/pdf", "application/zip", "application/x-cbz",
        "application/vnd.comicbook+zip", "application/octet-stream", "image/jpeg", "image/png")

    Scaffold(topBar = {
        TopAppBar(title = { Text("Nuevo episodio") },
            navigationIcon = { IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Volver") } })
    }) { pad ->
        Column(Modifier.padding(pad).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            OutlinedButton(onClick = { picker.launch(mimes) }, Modifier.fillMaxWidth(), enabled = state.stage == null) {
                Icon(Icons.Default.UploadFile, null); Spacer(Modifier.width(8.dp))
                Text("Elegir CBZ, PDF o imágenes")
            }
            Text("Idioma del texto del manga", style = MaterialTheme.typography.labelLarge)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SOURCE_LANGUAGES.forEach { (code, label) ->
                    FilterChip(state.sourceLanguage == code, { vm.setSourceLanguage(code) }, { Text(label) },
                        enabled = state.stage == null)
                }
            }
            if (state.uris.isEmpty()) {
                Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) {
                    Text("Aún no hay archivos", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            } else {
                Text("${state.uris.size} archivo(s) seleccionados", style = MaterialTheme.typography.labelLarge)
                LazyVerticalGrid(GridCells.Adaptive(96.dp), Modifier.weight(1f),
                    horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(state.uris) { uri ->
                        AsyncImage(uri, null, Modifier.aspectRatio(0.7f).clip(MaterialTheme.shapes.small),
                            contentScale = ContentScale.Crop)
                    }
                }
            }
            state.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            state.stage?.let {
                Text(it)
                LinearProgressIndicator(progress = { state.uploadProgress }, Modifier.fillMaxWidth())
                Text("Puedes salir de la app: la subida continúa y te avisaremos.",
                    style = MaterialTheme.typography.bodySmall)
                TextButton(onClick = vm::cancel) { Text("Cancelar subida") }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TextButton(onClick = vm::clear, enabled = state.stage == null && state.uris.isNotEmpty()) { Text("Limpiar") }
                Button(onClick = vm::upload, Modifier.weight(1f), enabled = state.uris.isNotEmpty() && state.stage == null) {
                    Text("Analizar y continuar")
                }
            }
        }
    }
}
