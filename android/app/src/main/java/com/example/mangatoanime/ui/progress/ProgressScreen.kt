package com.example.mangatoanime.ui.progress

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import coil.compose.AsyncImage
import com.example.mangatoanime.data.LibraryRepository
import com.example.mangatoanime.data.ProjectRepository
import com.example.mangatoanime.domain.Phase
import com.example.mangatoanime.domain.ProgressEvent
import com.example.mangatoanime.work.WorkScheduler
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch
import javax.inject.Inject

private val STAGES = mapOf(
    "queued" to "En cola", "ocr" to "Leyendo texto", "review" to "Guion listo", "inpaint" to "Limpiando globos",
    "animate" to "Animando viñetas", "tts" to "Generando voces", "sfx" to "Efectos de sonido",
    "render" to "Montando el episodio",
)

sealed interface ProgressNav {
    data object Play : ProgressNav
    data object Review : ProgressNav
}

@HiltViewModel
class ProgressViewModel @Inject constructor(
    savedState: SavedStateHandle,
    private val repo: ProjectRepository,
    private val library: LibraryRepository,
    private val scheduler: WorkScheduler,
) : ViewModel() {
    val projectId: String = checkNotNull(savedState["projectId"])
    private val _event = MutableStateFlow(ProgressEvent())
    val event = _event.asStateFlow()
    private val _retrying = MutableStateFlow(false)
    val retrying = _retrying.asStateFlow()
    private val _nav = Channel<ProgressNav>(Channel.BUFFERED)
    val nav = _nav.receiveAsFlow()
    private var job: Job? = null

    init { observe() }

    private fun observe() {
        job?.cancel()
        job = viewModelScope.launch {
            repo.observe(projectId).collect { e ->
                _event.value = e
                library.apply(projectId, e)
                when {
                    // Un análisis reintentado desde aquí acaba en revisión de guion: se manda allí
                    e.phase == Phase.REVIEW && !e.isTerminal -> { _nav.send(ProgressNav.Review); job?.cancel() }
                    e.status == "completed" -> {
                        scheduler.cancelWatch(projectId)
                        _nav.send(ProgressNav.Play)          // el reproductor resuelve descarga o streaming
                    }
                    e.status == "failed" -> scheduler.cancelWatch(projectId)
                }
            }
        }
    }

    /** Relanza en el servidor la fase que falló (análisis o render) y vuelve a escuchar. */
    fun retry() {
        viewModelScope.launch {
            _retrying.value = true
            runCatching { repo.retry(projectId) }
                .onSuccess {
                    _event.value = ProgressEvent()
                    scheduler.watchRender(projectId)
                    observe()
                }
                .onFailure { e -> _event.update { it.copy(error = "No se pudo reintentar: ${e.message}") } }
            _retrying.value = false
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ProgressScreen(
    onDone: (String) -> Unit,
    onNeedsReview: (String) -> Unit,
    onBack: () -> Unit,
    vm: ProgressViewModel = hiltViewModel(),
) {
    val e by vm.event.collectAsStateWithLifecycle()
    val retrying by vm.retrying.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) {
        vm.nav.collect {
            when (it) {
                ProgressNav.Play -> onDone(vm.projectId)
                ProgressNav.Review -> onNeedsReview(vm.projectId)
            }
        }
    }
    val animated by animateFloatAsState(e.progress / 100f, label = "progress")

    Scaffold(topBar = {
        TopAppBar(title = { Text("Generando episodio") },
            navigationIcon = { IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Volver") } })
    }) { pad ->
        Column(Modifier.padding(pad).fillMaxSize().padding(24.dp), Arrangement.Center, Alignment.CenterHorizontally) {
            e.previewUrl?.let {
                AsyncImage(it, null, Modifier.fillMaxWidth().aspectRatio(16f / 9f).padding(bottom = 24.dp))
            }
            if (e.status == "failed") {
                Text("No se pudo generar el episodio", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(8.dp))
                Text(e.error.orEmpty(), color = MaterialTheme.colorScheme.error, textAlign = TextAlign.Center)
                Spacer(Modifier.height(16.dp))
                Button(vm::retry, enabled = !retrying) { Text(if (retrying) "Reintentando…" else "Reintentar") }
                return@Column
            }
            Text("${e.progress}%", style = MaterialTheme.typography.displayMedium)
            Spacer(Modifier.height(8.dp))
            LinearProgressIndicator(progress = { animated }, Modifier.fillMaxWidth().height(8.dp))
            Spacer(Modifier.height(16.dp))
            Text(STAGES[e.stage] ?: e.stage, style = MaterialTheme.typography.titleMedium)
            e.eta?.let { Text("Tiempo restante aprox.: ${it / 60} min ${it % 60} s", style = MaterialTheme.typography.bodySmall) }
            e.error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            Spacer(Modifier.height(12.dp))
            Text("Puedes cerrar la app: te avisaremos cuando esté listo.",
                style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
        }
    }
}
