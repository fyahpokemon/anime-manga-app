package com.example.mangatoanime.ui.voices

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.example.mangatoanime.data.LibraryRepository
import com.example.mangatoanime.data.ProjectRepository
import com.example.mangatoanime.domain.Character
import com.example.mangatoanime.domain.Dialogue
import com.example.mangatoanime.domain.DubLanguages
import com.example.mangatoanime.domain.Phase
import com.example.mangatoanime.domain.VoiceProfile
import com.example.mangatoanime.work.WorkScheduler
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch
import java.util.Locale
import javax.inject.Inject

data class VoicesState(
    val loading: Boolean = true,
    val failed: Boolean = false,
    val characters: List<Character> = emptyList(),
    val dialogues: List<Dialogue> = emptyList(),
    val animationLevel: String = "basic",
    val languages: List<String> = DubLanguages.defaults(Locale.getDefault().language),
    val music: Boolean = true,
    val submitting: Boolean = false,
    val error: String? = null,
)

@HiltViewModel
class VoicesViewModel @Inject constructor(
    savedState: SavedStateHandle,
    private val repo: ProjectRepository,
    private val library: LibraryRepository,
    private val scheduler: WorkScheduler,
) : ViewModel() {
    val projectId: String = checkNotNull(savedState["projectId"])
    private val _state = MutableStateFlow(VoicesState())
    val state = _state.asStateFlow()
    private var polling: Job? = null

    init { poll() }

    /** El servidor hace OCR + detección de personajes y se detiene en "awaiting_review" (o "failed"). */
    private fun poll() {
        polling?.cancel()
        polling = viewModelScope.launch {
            var wait = 2_000L
            while (true) {
                try {
                    val r = repo.script(projectId)
                    when (r.status) {
                        Phase.REVIEW -> {
                            _state.update {
                                it.copy(loading = false, failed = false, error = null,
                                    characters = r.characters, dialogues = r.dialogues)
                            }
                            library.setPhase(projectId, Phase.REVIEW)
                            return@launch
                        }
                        Phase.FAILED -> {
                            _state.update { it.copy(loading = false, failed = true, error = r.error) }
                            library.setPhase(projectId, Phase.FAILED, 0, r.error)
                            return@launch
                        }
                        else -> _state.update { it.copy(error = null) }
                    }
                    wait = 2_000L
                } catch (e: Exception) {
                    if (e is kotlinx.coroutines.CancellationException) throw e
                    _state.update { it.copy(error = "Sin conexión, reintentando…") }
                    wait = (wait * 2).coerceAtMost(30_000L)      // backoff: no martillear un servidor caído
                }
                delay(wait)
            }
        }
    }

    fun retry() {
        viewModelScope.launch {
            _state.update { VoicesState() }
            runCatching { repo.retry(projectId) }
                .onSuccess { library.setPhase(projectId, Phase.ANALYZING); poll() }
                .onFailure { e -> _state.update { it.copy(loading = false, failed = true, error = e.message) } }
        }
    }

    fun updateVoice(id: String, transform: (VoiceProfile) -> VoiceProfile) = _state.update { s ->
        s.copy(characters = s.characters.map { if (it.id == id) it.copy(voice = transform(it.voice)) else it })
    }
    fun rename(id: String, name: String) = _state.update { s ->
        s.copy(characters = s.characters.map { if (it.id == id) it.copy(name = name) else it })
    }
    fun editLine(id: String, text: String) = _state.update { s ->
        s.copy(dialogues = s.dialogues.map { if (it.id == id) it.copy(text = text) else it })
    }
    fun setSpeaker(id: String, characterId: String) = _state.update { s ->
        s.copy(dialogues = s.dialogues.map { if (it.id == id) it.copy(speaker = characterId) else it })
    }
    fun setLevel(level: String) = _state.update { it.copy(animationLevel = level) }
    fun setMusic(on: Boolean) = _state.update { it.copy(music = on) }

    /** Activa/desactiva un idioma. El orden de selección importa: el primero es el idioma principal. */
    fun toggleLanguage(code: String) = _state.update { s ->
        val l = s.languages
        when {
            code in l -> if (l.size > 1) s.copy(languages = l - code) else s        // al menos uno
            l.size >= DubLanguages.MAX -> s
            else -> s.copy(languages = l + code)
        }
    }

    fun makePrimary(code: String) = _state.update { s ->
        if (code in s.languages) s.copy(languages = listOf(code) + (s.languages - code)) else s
    }

    fun start(onStarted: () -> Unit) = viewModelScope.launch {
        val s = _state.value
        _state.update { it.copy(submitting = true, error = null) }
        // Líneas vaciadas a propósito = el usuario quiere que no se doblen: se envían como texto vacío
        runCatching { repo.saveAndStart(projectId, s.characters, s.dialogues, s.animationLevel, s.languages, s.music) }
            .onSuccess {
                library.setPhase(projectId, Phase.RENDERING)
                scheduler.watchRender(projectId)
                onStarted()
            }
            .onFailure { e -> _state.update { it.copy(submitting = false, error = e.message) } }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun VoicesScreen(onStarted: (String) -> Unit, onBack: () -> Unit, vm: VoicesViewModel = hiltViewModel()) {
    val s by vm.state.collectAsStateWithLifecycle()
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val ready = !s.loading && !s.failed

    Scaffold(
        topBar = {
            Column {
                TopAppBar(
                    title = { Text("Revisar guion") },
                    navigationIcon = { IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Volver") } },
                )
                if (ready) {
                    PrimaryTabRow(selectedTabIndex = tab) {
                        Tab(tab == 0, { tab = 0 }, text = { Text("Personajes (${s.characters.size})") })
                        Tab(tab == 1, { tab = 1 }, text = { Text("Diálogos (${s.dialogues.size})") })
                    }
                }
            }
        },
        bottomBar = {
            if (ready) Surface(tonalElevation = 3.dp) {
                Column(Modifier.navigationBarsPadding().padding(16.dp)) {
                    s.error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                    Button({ vm.start { onStarted(vm.projectId) } }, Modifier.fillMaxWidth(), enabled = !s.submitting) {
                        Text(if (s.submitting) "Enviando…" else "Generar episodio")
                    }
                }
            }
        },
    ) { pad ->
        when {
            s.loading -> Column(Modifier.padding(pad).fillMaxSize(), Arrangement.Center, Alignment.CenterHorizontally) {
                CircularProgressIndicator(); Spacer(Modifier.height(16.dp))
                Text("Detectando texto y personajes…")
                s.error?.let { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall) }
            }
            s.failed -> Column(Modifier.padding(pad).fillMaxSize().padding(24.dp), Arrangement.Center, Alignment.CenterHorizontally) {
                Text("No se pudo leer el capítulo", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(8.dp))
                Text(s.error.orEmpty(), color = MaterialTheme.colorScheme.error, textAlign = TextAlign.Center)
                Spacer(Modifier.height(16.dp))
                Button(vm::retry) { Text("Reintentar análisis") }
            }
            tab == 0 -> CharactersTab(s, vm, Modifier.padding(pad))
            else -> DialoguesTab(s, vm, Modifier.padding(pad))
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CharactersTab(s: VoicesState, vm: VoicesViewModel, modifier: Modifier) {
    LazyColumn(modifier, contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { EpisodeOptions(s, vm) }
        item {
            Text("Nivel de animación", style = MaterialTheme.typography.titleSmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("basic" to "Básica (zoom)", "premium" to "Premium (capas 3D)").forEach { (k, label) ->
                    FilterChip(s.animationLevel == k, { vm.setLevel(k) }, { Text(label) })
                }
            }
        }
        items(s.characters, key = { it.id }) { c ->
            ElevatedCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(c.name, { vm.rename(c.id, it) }, label = { Text("Personaje") },
                        singleLine = true, modifier = Modifier.fillMaxWidth())
                    if (c.sampleText.isNotBlank())
                        Text("“${c.sampleText}”", style = MaterialTheme.typography.bodySmall,
                            maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text("Género", style = MaterialTheme.typography.labelMedium)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("male" to "Masculina", "female" to "Femenina", "neutral" to "Neutra").forEach { (k, l) ->
                            FilterChip(c.voice.gender == k, { vm.updateVoice(c.id) { v -> v.copy(gender = k) } }, { Text(l) })
                        }
                    }
                    Text("Tono", style = MaterialTheme.typography.labelMedium)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("calm" to "Calmo", "energetic" to "Enérgico", "deep" to "Grave", "soft" to "Suave").forEach { (k, l) ->
                            FilterChip(c.voice.tone == k, { vm.updateVoice(c.id) { v -> v.copy(tone = k) } }, { Text(l) })
                        }
                    }
                    Text("Agudo / Grave", style = MaterialTheme.typography.labelMedium)
                    Slider(c.voice.pitch, { p -> vm.updateVoice(c.id) { v -> v.copy(pitch = p) } })
                }
            }
        }
    }
}

/** Idiomas de doblaje (cada uno trae también sus subtítulos) y banda sonora. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EpisodeOptions(s: VoicesState, vm: VoicesViewModel) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Idiomas de doblaje", style = MaterialTheme.typography.titleSmall)
        Text(
            "Cada idioma incluye su pista de voz y sus subtítulos; podrás cambiar ambos al ver el episodio. " +
                "Hasta ${DubLanguages.MAX}.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            DubLanguages.ALL.forEach { (code, label) ->
                FilterChip(selected = code in s.languages, onClick = { vm.toggleLanguage(code) }, label = { Text(label) })
            }
        }
        if (s.languages.size > 1) {
            Text("Idioma principal (el que suena al empezar)", style = MaterialTheme.typography.labelMedium)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                s.languages.forEach { code ->
                    val label = DubLanguages.ALL.first { it.first == code }.second
                    FilterChip(selected = s.languages.first() == code, onClick = { vm.makePrimary(code) }, label = { Text(label) })
                }
            }
        }
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Banda sonora", style = MaterialTheme.typography.titleSmall)
                Text("Música de fondo según el ambiente de cada escena; baja sola cuando hablan.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Switch(checked = s.music, onCheckedChange = vm::setMusic)
        }
    }
}

/** Corrección del OCR antes de gastar GPU: texto de cada globo y quién lo dice. */
@Composable
private fun DialoguesTab(s: VoicesState, vm: VoicesViewModel, modifier: Modifier) {
    if (s.dialogues.isEmpty()) {
        Box(modifier.fillMaxSize().padding(24.dp), Alignment.Center) {
            Text("No se detectaron diálogos. El episodio tendrá solo animación y efectos.", textAlign = TextAlign.Center)
        }
        return
    }
    val names = s.characters.associate { it.id to it.name }
    LazyColumn(modifier, contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item {
            Text("Corrige lo que el OCR haya leído mal. Deja una línea vacía para que no se doble.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        items(s.dialogues, key = { it.id }) { d ->
            OutlinedCard {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    SpeakerPicker(current = names[d.speaker] ?: "Sin asignar", characters = s.characters,
                        onPick = { vm.setSpeaker(d.id, it) })
                    OutlinedTextField(d.text, { vm.editLine(d.id, it) }, Modifier.fillMaxWidth(), minLines = 1, maxLines = 4)
                }
            }
        }
    }
}

@Composable
private fun SpeakerPicker(current: String, characters: List<Character>, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        AssistChip(onClick = { open = true }, label = { Text(current) },
            trailingIcon = { Icon(Icons.Default.ArrowDropDown, null) })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            characters.forEach { c ->
                DropdownMenuItem(text = { Text(c.name) }, onClick = { onPick(c.id); open = false })
            }
        }
    }
}
