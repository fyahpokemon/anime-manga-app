package com.example.mangatoanime.ui.library

import android.text.format.DateUtils
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.DownloadDone
import androidx.compose.material.icons.filled.ErrorOutline
import androidx.compose.material.icons.filled.Movie
import androidx.compose.material3.*
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import coil.compose.AsyncImage
import com.example.mangatoanime.data.LibraryRepository
import com.example.mangatoanime.data.ServerConfig
import com.example.mangatoanime.data.auth.SessionManager
import com.example.mangatoanime.data.db.ProjectEntity
import com.example.mangatoanime.data.userMessage
import com.example.mangatoanime.domain.Phase
import com.example.mangatoanime.download.DlState
import com.example.mangatoanime.download.DownloadUi
import com.example.mangatoanime.download.EpisodeDownloads
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import java.io.File
import javax.inject.Inject

@HiltViewModel
class LibraryViewModel @Inject constructor(
    private val library: LibraryRepository,
    private val downloads: EpisodeDownloads,
    private val session: SessionManager,
    private val server: ServerConfig,
) : ViewModel() {
    val serverUrl = server.url
    private val _offline = MutableStateFlow(false)
    /** true si el servidor no responde: se muestra un aviso con acceso a la configuración. */
    val offline = _offline.asStateFlow()
    val projects = library.projects.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val downloadStates = downloads.states()
    val user = session.user
    val notice = session.notice
    private val _refreshing = MutableStateFlow(false)
    val refreshing = _refreshing.asStateFlow()
    private val _message = MutableStateFlow<String?>(null)
    val message = _message.asStateFlow()

    init { refresh() }

    fun refresh() {
        viewModelScope.launch {
            _refreshing.value = true
            try {
                val token = session.ensureSession()
                _offline.value = token == null || !library.refresh()
            } finally {
                _refreshing.value = false
            }
        }
    }

    fun delete(p: ProjectEntity) {
        viewModelScope.launch {
            runCatching { downloads.remove(p.id); library.delete(p.id) }
                .onFailure { _message.value = "No se pudo borrar: ${it.userMessage()}" }
        }
    }

    fun download(p: ProjectEntity) {
        viewModelScope.launch {
            runCatching { downloads.start(p.id, p.title) }
                .onFailure { _message.value = "No se pudo descargar: ${it.userMessage()}" }
        }
    }

    fun removeDownload(p: ProjectEntity) {
        viewModelScope.launch { downloads.remove(p.id) }
    }

    fun messageShown() {
        _message.value = null
        session.noticeShown()
    }
}

private data class StatusUi(val label: String, val color: Color, val showProgress: Boolean)

@Composable
private fun statusOf(p: ProjectEntity): StatusUi {
    val c = MaterialTheme.colorScheme
    return when (p.phase) {
        Phase.UPLOADING -> StatusUi("Subiendo… ${p.progress}%", c.secondary, true)
        Phase.ANALYZING -> StatusUi("Leyendo el capítulo…", c.secondary, true)
        Phase.REVIEW -> StatusUi("Listo para revisar el guion", c.tertiary, false)
        Phase.RENDERING -> StatusUi("Generando… ${p.progress}%", c.primary, true)
        Phase.COMPLETED -> StatusUi("Listo para ver", Color(0xFF6FD08C), false)
        else -> StatusUi(p.error?.let { "Error: $it" } ?: "Error", c.error, false)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LibraryScreen(
    onNew: () -> Unit,
    onOpen: (ProjectEntity) -> Unit,
    onAccount: () -> Unit,
    onServer: () -> Unit,
    vm: LibraryViewModel = hiltViewModel(),
) {
    val offline by vm.offline.collectAsStateWithLifecycle()
    val serverUrl by vm.serverUrl.collectAsStateWithLifecycle()
    val projects by vm.projects.collectAsStateWithLifecycle()
    val dls by vm.downloadStates.collectAsStateWithLifecycle()
    val user by vm.user.collectAsStateWithLifecycle()
    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    val message by vm.message.collectAsStateWithLifecycle()
    val notice by vm.notice.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    var toDelete by remember { mutableStateOf<ProjectEntity?>(null) }
    var toUndownload by remember { mutableStateOf<ProjectEntity?>(null) }

    LaunchedEffect(message, notice) {
        (message ?: notice)?.let { snackbar.showSnackbar(it); vm.messageShown() }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Mis episodios") },
                actions = {
                    IconButton(onAccount) {
                        BadgedBox(badge = { if (user?.guest != false) Badge() }) {
                            Icon(Icons.Default.AccountCircle, "Cuenta")
                        }
                    }
                },
            )
        },
        floatingActionButton = {
            ExtendedFloatingActionButton(onClick = onNew, icon = { Icon(Icons.Default.Add, null) },
                text = { Text("Nuevo episodio") })
        },
        snackbarHost = { SnackbarHost(snackbar) },
    ) { pad ->
        PullToRefreshBox(isRefreshing = refreshing, onRefresh = vm::refresh, modifier = Modifier.padding(pad).fillMaxSize()) {
            val list = projects
            if (offline && list.isNullOrEmpty()) {
                ServerBanner(serverUrl, onRetry = vm::refresh, onConfigure = onServer)
                return@PullToRefreshBox
            }
            when {
                list == null -> Unit
                list.isEmpty() -> EmptyState(onNew)
                else -> LazyColumn(
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 96.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    if (offline) item(key = "offline") {
                        Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)) {
                            Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                                Icon(Icons.Default.CloudOff, null, tint = MaterialTheme.colorScheme.onErrorContainer)
                                Spacer(Modifier.width(12.dp))
                                Text("Sin conexión con el servidor. Puedes ver lo descargado.",
                                    Modifier.weight(1f), color = MaterialTheme.colorScheme.onErrorContainer,
                                    style = MaterialTheme.typography.bodySmall)
                                TextButton(onServer) { Text("Configurar") }
                            }
                        }
                    }
                    items(list, key = { it.id }) { p ->
                        ProjectCard(
                            p, dls[p.id],
                            onClick = { onOpen(p) },
                            onDelete = { toDelete = p },
                            onDownload = {
                                when (dls[p.id]?.state) {
                                    null, DlState.FAILED -> vm.download(p)
                                    DlState.COMPLETED -> toUndownload = p
                                    else -> vm.removeDownload(p)        // en curso: cancelar
                                }
                            },
                        )
                    }
                }
            }
        }
    }

    toDelete?.let { p ->
        AlertDialog(
            onDismissRequest = { toDelete = null },
            title = { Text("¿Borrar episodio?") },
            text = { Text("Se borrará «${p.title}» de tu cuenta y de este dispositivo.") },
            confirmButton = { TextButton({ vm.delete(p); toDelete = null }) { Text("Borrar") } },
            dismissButton = { TextButton({ toDelete = null }) { Text("Cancelar") } },
        )
    }
    toUndownload?.let { p ->
        AlertDialog(
            onDismissRequest = { toUndownload = null },
            title = { Text("¿Quitar la descarga?") },
            text = { Text("«${p.title}» seguirá en tu cuenta para verlo en streaming.") },
            confirmButton = { TextButton({ vm.removeDownload(p); toUndownload = null }) { Text("Quitar") } },
            dismissButton = { TextButton({ toUndownload = null }) { Text("Cancelar") } },
        )
    }
}

@Composable
private fun ServerBanner(url: String, onRetry: () -> Unit, onConfigure: () -> Unit) {
    Column(Modifier.fillMaxSize().padding(24.dp), Arrangement.Center, Alignment.CenterHorizontally) {
        Icon(Icons.Default.CloudOff, null, Modifier.size(56.dp), tint = MaterialTheme.colorScheme.error)
        Spacer(Modifier.height(16.dp))
        Text("No se puede conectar con el servidor", style = MaterialTheme.typography.titleMedium)
        Spacer(Modifier.height(4.dp))
        Text(url.removeSuffix("/"), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(8.dp))
        Text("Arranca el servidor en tu ordenador e indica su dirección. Los episodios descargados se pueden ver igualmente.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(16.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onRetry) { Text("Reintentar") }
            Button(onConfigure) { Text("Configurar servidor") }
        }
    }
}

@Composable
private fun EmptyState(onNew: () -> Unit) {
    Column(Modifier.fillMaxSize().padding(32.dp), Arrangement.Center, Alignment.CenterHorizontally) {
        Icon(Icons.Default.Movie, null, Modifier.size(56.dp), tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(16.dp))
        Text("Aún no tienes episodios", style = MaterialTheme.typography.titleMedium)
        Spacer(Modifier.height(4.dp))
        Text("Importa un capítulo en CBZ, PDF o imágenes y conviértelo en anime.",
            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(16.dp))
        Button(onClick = onNew) { Text("Importar capítulo") }
    }
}

@Composable
private fun ProjectCard(
    p: ProjectEntity,
    dl: DownloadUi?,
    onClick: () -> Unit,
    onDelete: () -> Unit,
    onDownload: () -> Unit,
) {
    val st = statusOf(p)
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(width = 64.dp, height = 90.dp).clip(MaterialTheme.shapes.small)
                .background(MaterialTheme.colorScheme.surfaceContainerHigh)) {
                val model: Any? = p.thumbPath?.let { File(it) }?.takeIf { it.exists() } ?: p.thumbUrl
                if (model != null) AsyncImage(model, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(p.title, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    if (dl?.state == DlState.COMPLETED) "Descargado · disponible sin conexión" else st.label,
                    style = MaterialTheme.typography.bodyMedium, color = st.color,
                    maxLines = 2, overflow = TextOverflow.Ellipsis,
                )
                if (st.showProgress) {
                    if (p.progress in 1..99) LinearProgressIndicator(progress = { p.progress / 100f }, Modifier.fillMaxWidth())
                    else LinearProgressIndicator(Modifier.fillMaxWidth())
                }
                Text(DateUtils.getRelativeTimeSpanString(p.createdAt).toString(),
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (p.phase == Phase.COMPLETED) DownloadButton(dl, onDownload)
            IconButton(onClick = onDelete) { Icon(Icons.Default.DeleteOutline, "Borrar") }
        }
    }
}

@Composable
private fun DownloadButton(dl: DownloadUi?, onClick: () -> Unit) {
    val percent = dl?.percent ?: 0f
    IconButton(onClick = onClick) {
        when (dl?.state) {
            null -> Icon(Icons.Default.Download, "Descargar para ver sin conexión")
            DlState.COMPLETED -> Icon(Icons.Default.DownloadDone, "Descargado", tint = Color(0xFF6FD08C))
            DlState.FAILED -> Icon(Icons.Default.ErrorOutline, "Descarga fallida, reintentar", tint = MaterialTheme.colorScheme.error)
            DlState.DOWNLOADING ->
                if (percent > 0f) CircularProgressIndicator(progress = { percent / 100f }, Modifier.size(24.dp), strokeWidth = 3.dp)
                else CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 3.dp)
            else -> CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 3.dp)   // en cola / pausada / quitando
        }
    }
}
