package com.example.mangatoanime.ui.player

import android.view.ViewGroup
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.TrackSelectionParameters
import androidx.media3.common.Tracks
import androidx.media3.common.PlaybackParameters
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.ui.PlayerView
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.example.mangatoanime.data.LocalStore
import com.example.mangatoanime.data.ProjectRepository
import com.example.mangatoanime.data.userMessage
import com.example.mangatoanime.download.EpisodeDownloads
import com.example.mangatoanime.ui.AnimePink
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.util.Locale
import javax.inject.Inject

sealed interface PlayerSource {
    data object Loading : PlayerSource
    data class Ready(val item: MediaItem, val offline: Boolean) : PlayerSource
    data class Error(val message: String) : PlayerSource
}

@HiltViewModel
class PlayerViewModel @Inject constructor(
    savedState: SavedStateHandle,
    private val downloads: EpisodeDownloads,
    private val repo: ProjectRepository,
    private val prefs: LocalStore,
) : ViewModel() {
    var audioLanguage: String?
        get() = prefs.audioLanguage
        set(v) { prefs.audioLanguage = v }
    var subtitleLanguage: String?
        get() = prefs.subtitleLanguage
        set(v) { prefs.subtitleLanguage = v }

    private val projectId: String = checkNotNull(savedState["projectId"])
    val dataSourceFactory = downloads.playbackDataSourceFactory()
    private val _source = MutableStateFlow<PlayerSource>(PlayerSource.Loading)
    val source = _source.asStateFlow()

    init { load() }

    fun load() {
        viewModelScope.launch {
            _source.value = PlayerSource.Loading
            val local = downloads.completedMediaItem(projectId)
            _source.value = if (local != null) {
                PlayerSource.Ready(local, offline = true)
            } else {
                // Misma clave de caché que la descarga: si está a medias, se aprovecha lo ya bajado
                runCatching { repo.resultUrl(projectId) }.fold(
                    { PlayerSource.Ready(MediaItem.Builder().setUri(it).setCustomCacheKey(projectId).build(), offline = false) },
                    { PlayerSource.Error(it.userMessage()) },
                )
            }
        }
    }
}

@Composable
fun PlayerScreen(onBack: () -> Unit, vm: PlayerViewModel = hiltViewModel()) {
    val source by vm.source.collectAsStateWithLifecycle()
    when (val s = source) {
        PlayerSource.Loading -> Box(Modifier.fillMaxSize().background(Color.Black), Alignment.Center) {
            CircularProgressIndicator(color = AnimePink)
        }
        is PlayerSource.Error -> Column(
            Modifier.fillMaxSize().background(Color.Black).padding(24.dp),
            Arrangement.Center, Alignment.CenterHorizontally,
        ) {
            Text("No se puede reproducir", color = Color.White, style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(8.dp))
            Text(s.message, color = Color.White.copy(alpha = 0.7f))
            Spacer(Modifier.height(16.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onBack) { Text("Volver") }
                Button(vm::load) { Text("Reintentar") }
            }
        }
        is PlayerSource.Ready -> VideoPlayer(s.item, vm.dataSourceFactory, s.offline, vm, onBack)
    }
}

@androidx.annotation.OptIn(UnstableApi::class)
@Composable
private fun VideoPlayer(
    item: MediaItem,
    dataSourceFactory: DataSource.Factory,
    offline: Boolean,
    vm: PlayerViewModel,
    onBack: () -> Unit,
) {
    val ctx = LocalContext.current
    val player = remember(item) {
        ExoPlayer.Builder(ctx).setMediaSourceFactory(DefaultMediaSourceFactory(dataSourceFactory)).build().apply {
            // El MP4 trae una pista de audio y otra de subtítulos por idioma: se eligen por preferencia
            trackSelectionParameters = trackSelectionParameters.withLanguages(vm.audioLanguage, vm.subtitleLanguage)
            setMediaItem(item); prepare(); playWhenReady = true   // HLS o MP4 se detectan solos
        }
    }
    var tracks by remember { mutableStateOf(Tracks.EMPTY) }
    var audioLang by remember { mutableStateOf(vm.audioLanguage) }
    var subLang by remember { mutableStateOf(vm.subtitleLanguage) }
    fun applyLanguages() {
        player.trackSelectionParameters = player.trackSelectionParameters.withLanguages(audioLang, subLang)
        vm.audioLanguage = audioLang
        vm.subtitleLanguage = subLang
    }

    val owner = LocalLifecycleOwner.current
    DisposableEffect(owner, player) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_PAUSE) player.pause() }
        owner.lifecycle.addObserver(obs)
        onDispose { owner.lifecycle.removeObserver(obs); player.release() }
    }

    var playing by remember { mutableStateOf(true) }
    var position by remember { mutableLongStateOf(0L) }
    var duration by remember { mutableLongStateOf(0L) }
    var buffering by remember { mutableStateOf(true) }
    var speed by remember { mutableFloatStateOf(1f) }
    var controls by remember { mutableStateOf(true) }
    var dragging by remember { mutableStateOf(false) }

    DisposableEffect(player) {
        val l = object : Player.Listener {
            override fun onIsPlayingChanged(isPlaying: Boolean) { playing = isPlaying }
            override fun onTracksChanged(t: Tracks) { tracks = t }
            override fun onPlaybackStateChanged(state: Int) {
                buffering = state == Player.STATE_BUFFERING
                if (state == Player.STATE_READY) duration = player.duration.coerceAtLeast(0)
            }
        }
        player.addListener(l); onDispose { player.removeListener(l) }
    }
    LaunchedEffect(player) { while (true) { if (!dragging) position = player.currentPosition; delay(250) } }
    LaunchedEffect(controls, playing, dragging) {
        if (controls && playing && !dragging) { delay(3_000); controls = false }
    }

    Box(Modifier.fillMaxSize().background(Color.Black)
        .clickable(remember { MutableInteractionSource() }, null) { controls = !controls }) {
        AndroidView(
            factory = { PlayerView(it).apply {
                this.player = player; useController = false
                layoutParams = ViewGroup.LayoutParams(-1, -1)
            } },
            modifier = Modifier.fillMaxSize(),
        )
        if (buffering) CircularProgressIndicator(Modifier.align(Alignment.Center), color = AnimePink)

        AnimatedVisibility(controls, Modifier.fillMaxSize()) {
            Box(Modifier.fillMaxSize().background(Brush.verticalGradient(
                listOf(Color(0xAA000000), Color.Transparent, Color(0xDD000000))))) {
                Row(Modifier.align(Alignment.TopStart).statusBarsPadding(), verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Volver", tint = Color.White) }
                    if (offline) AssistChip({}, { Text("Descargado", color = Color.White) },
                        leadingIcon = { Icon(Icons.Default.DownloadDone, null, tint = Color.White) })
                }
                Row(Modifier.align(Alignment.Center), horizontalArrangement = Arrangement.spacedBy(32.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    IconButton({ player.seekTo((player.currentPosition - 10_000).coerceAtLeast(0)) }) {
                        Icon(Icons.Default.Replay10, "−10 s", tint = Color.White, modifier = Modifier.size(40.dp))
                    }
                    FilledIconButton({ if (player.isPlaying) player.pause() else player.play() },
                        Modifier.size(72.dp), colors = IconButtonDefaults.filledIconButtonColors(containerColor = AnimePink)) {
                        Icon(if (playing) Icons.Default.Pause else Icons.Default.PlayArrow, null, Modifier.size(40.dp))
                    }
                    IconButton({ player.seekTo((player.currentPosition + 10_000).coerceAtMost(duration)) }) {
                        Icon(Icons.Default.Forward10, "+10 s", tint = Color.White, modifier = Modifier.size(40.dp))
                    }
                }
                Column(Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(16.dp)) {
                    Slider(
                        value = if (duration > 0) position / duration.toFloat() else 0f,
                        onValueChange = { dragging = true; position = (it * duration).toLong() },
                        onValueChangeFinished = { player.seekTo(position); dragging = false },
                        colors = SliderDefaults.colors(thumbColor = AnimePink, activeTrackColor = AnimePink),
                    )
                    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                        Text("${fmt(position)} / ${fmt(duration)}", color = Color.White, style = MaterialTheme.typography.labelMedium)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            val audioOptions = tracks.languages(C.TRACK_TYPE_AUDIO)
                            val subOptions = tracks.languages(C.TRACK_TYPE_TEXT)
                            val currentAudio = tracks.selectedLanguage(C.TRACK_TYPE_AUDIO)
                            if (audioOptions.size > 1) {
                                LanguageMenu(
                                    icon = Icons.Default.RecordVoiceOver,
                                    label = currentAudio?.let(::languageName) ?: "Audio",
                                    options = audioOptions.map { it to languageName(it) },
                                    selected = currentAudio,
                                    onSelect = { audioLang = it; applyLanguages() },
                                )
                            }
                            if (subOptions.isNotEmpty()) {
                                LanguageMenu(
                                    icon = Icons.Default.ClosedCaption,
                                    label = subLang?.let(::languageName) ?: "No",
                                    options = listOf<Pair<String?, String>>(null to "Desactivados") +
                                        subOptions.map { it to languageName(it) },
                                    selected = subLang,
                                    onSelect = { subLang = it; applyLanguages() },
                                )
                            }
                            AssistChip({ player.seekTo((player.currentPosition + 85_000).coerceAtMost(duration)) },
                                { Text("Saltar 85 s", color = Color.White) })
                            AssistChip({
                                speed = when (speed) { 1f -> 1.25f; 1.25f -> 1.5f; 1.5f -> 2f; else -> 1f }
                                player.playbackParameters = PlaybackParameters(speed)
                            }, { Text("${speed}x", color = Color.White) })
                        }
                    }
                }
            }
        }
    }
}

private fun fmt(ms: Long): String { val s = ms / 1000; return "%d:%02d".format(s / 60, s % 60) }


/** Preferencias de idioma: audio por idioma (null = el predeterminado del archivo), subtítulos o ninguno. */
private fun TrackSelectionParameters.withLanguages(audio: String?, subtitles: String?): TrackSelectionParameters =
    buildUpon()
        .setPreferredAudioLanguage(audio)
        .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, subtitles == null)
        .setPreferredTextLanguage(subtitles)
        .setSelectUndeterminedTextLanguage(false)
        .build()

/** Idiomas (ISO 639-1, normalizados por Media3) de las pistas de un tipo, en el orden del archivo. */
private fun Tracks.languages(type: Int): List<String> =
    groups.filter { it.type == type }
        .mapNotNull { g -> (0 until g.length).firstNotNullOfOrNull { g.getTrackFormat(it).language } }
        .distinct()

private fun Tracks.selectedLanguage(type: Int): String? =
    groups.firstOrNull { it.type == type && it.isSelected }
        ?.let { g -> (0 until g.length).firstNotNullOfOrNull { g.getTrackFormat(it).language } }

/** "spa"/"es" -> "Español" (en el idioma del propio idioma, como en los menús de las plataformas de streaming). */
private fun languageName(code: String): String {
    val l = Locale.forLanguageTag(code)
    return l.getDisplayLanguage(l).replaceFirstChar { it.titlecase(l) }.ifBlank { code }
}

@Composable
private fun <T> LanguageMenu(
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    label: String,
    options: List<Pair<T, String>>,
    selected: T?,
    onSelect: (T) -> Unit,
) {
    var open by remember { mutableStateOf(false) }
    Box {
        AssistChip(
            onClick = { open = true },
            label = { Text(label, color = Color.White) },
            leadingIcon = { Icon(icon, null, tint = Color.White) },
        )
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            options.forEach { (value, name) ->
                DropdownMenuItem(
                    text = { Text(name) },
                    onClick = { onSelect(value); open = false },
                    trailingIcon = { if (value == selected) Icon(Icons.Default.Check, null) },
                )
            }
        }
    }
}
