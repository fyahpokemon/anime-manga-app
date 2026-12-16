package com.example.mangatoanime.download

import android.content.Context
import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.MediaItem
import androidx.media3.common.util.UnstableApi
import androidx.media3.database.StandaloneDatabaseProvider
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.datasource.cache.NoOpCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import androidx.media3.exoplayer.offline.Download
import androidx.media3.exoplayer.offline.DownloadManager
import androidx.media3.exoplayer.offline.DownloadRequest
import androidx.media3.exoplayer.offline.DownloadService
import com.example.mangatoanime.data.ProjectRepository
import com.example.mangatoanime.di.AppScope
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.concurrent.Executors
import javax.inject.Inject
import javax.inject.Singleton

enum class DlState { QUEUED, DOWNLOADING, COMPLETED, FAILED, PAUSED, REMOVING }

data class DownloadUi(val state: DlState, val percent: Float)

/**
 * Descargas de episodios para verlos sin conexión (Media3).
 *
 * - Un único DownloadManager y una única SimpleCache sin desalojo (NoOpCacheEvictor): lo descargado no se borra
 *   solo. Está en filesDir, no en cacheDir, para que el sistema no lo purgue.
 * - La clave de caché es el id del episodio, no la URL: las URLs prefirmadas caducan, y al reanudar una descarga
 *   con una URL nueva se aprovecha lo ya bajado.
 * - El DownloadManager se usa siempre desde el hilo principal (requisito de Media3).
 */
@OptIn(UnstableApi::class)
@Singleton
class EpisodeDownloads @Inject constructor(
    @ApplicationContext private val ctx: Context,
    private val repo: ProjectRepository,
    @AppScope private val scope: CoroutineScope,
) {
    private val db by lazy { StandaloneDatabaseProvider(ctx) }
    private val cache by lazy { SimpleCache(File(ctx.filesDir, "downloads"), NoOpCacheEvictor(), db) }
    private val http by lazy { DefaultHttpDataSource.Factory().setAllowCrossProtocolRedirects(true) }

    val manager: DownloadManager by lazy {
        DownloadManager(ctx, db, cache, http, Executors.newFixedThreadPool(2)).apply {
            maxParallelDownloads = 2
            addListener(object : DownloadManager.Listener {
                override fun onInitialized(downloadManager: DownloadManager) = publish()
                override fun onDownloadChanged(dm: DownloadManager, download: Download, finalException: Exception?) = publish()
                override fun onDownloadRemoved(dm: DownloadManager, download: Download) = publish()
            })
        }
    }

    private val _states = MutableStateFlow<Map<String, DownloadUi>>(emptyMap())
    private var polling: Job? = null

    /** Estado por id de episodio. Al suscribirse se inicializa el gestor (lee el índice de descargas). */
    fun states(): StateFlow<Map<String, DownloadUi>> {
        scope.launch(Dispatchers.Main) { manager; publish() }
        return _states.asStateFlow()
    }

    /** Pide una URL fresca y encola la descarga (o la reanuda si falló: misma clave de caché). */
    suspend fun start(projectId: String, title: String) {
        val url = repo.resultUrl(projectId)
        val request = DownloadRequest.Builder(projectId, Uri.parse(url))
            .setCustomCacheKey(projectId)
            .setData(title.toByteArray())
            .build()
        withContext(Dispatchers.Main) {
            DownloadService.sendAddDownload(ctx, EpisodeDownloadService::class.java, request, false)
        }
    }

    suspend fun remove(projectId: String) = withContext(Dispatchers.Main) { manager.removeDownload(projectId) }

    suspend fun removeAll() = withContext(Dispatchers.Main) { manager.removeAllDownloads() }

    /** MediaItem local si el episodio está descargado entero; null si hay que hacer streaming. */
    suspend fun completedMediaItem(projectId: String): MediaItem? = withContext(Dispatchers.Main) {
        manager.downloadIndex.getDownload(projectId)
            ?.takeIf { it.state == Download.STATE_COMPLETED }
            ?.request?.toMediaItem()
    }

    /**
     * Fuente de datos del reproductor: lee de la descarga si existe y, si no, hace streaming normal.
     * No escribe en la caché de descargas (el streaming no debe llenarla sin control).
     */
    fun playbackDataSourceFactory(): DataSource.Factory = CacheDataSource.Factory()
        .setCache(cache)
        .setUpstreamDataSourceFactory(DefaultDataSource.Factory(ctx, http))
        .setCacheWriteDataSinkFactory(null)

    private fun publish() {
        val map = HashMap<String, DownloadUi>()
        manager.downloadIndex.getDownloads().use { c ->
            while (c.moveToNext()) map[c.download.request.id] = c.download.toUi()
        }
        // El índice en disco no refleja el % en curso: se toma de las descargas activas
        manager.currentDownloads.forEach { map[it.request.id] = it.toUi() }
        _states.value = map
        val active = map.values.any { it.state == DlState.DOWNLOADING || it.state == DlState.QUEUED }
        if (active && polling?.isActive != true) {
            // El listener no avisa del progreso: se sondea cada segundo mientras haya descargas en curso
            polling = scope.launch(Dispatchers.Main) {
                while (isActive) { delay(1_000); publish() }
            }
        } else if (!active) {
            polling?.cancel()
            polling = null
        }
    }

    private fun Download.toUi() = DownloadUi(
        state = when (state) {
            Download.STATE_QUEUED, Download.STATE_RESTARTING -> DlState.QUEUED
            Download.STATE_DOWNLOADING -> DlState.DOWNLOADING
            Download.STATE_COMPLETED -> DlState.COMPLETED
            Download.STATE_FAILED -> DlState.FAILED
            Download.STATE_STOPPED -> DlState.PAUSED
            else -> DlState.REMOVING
        },
        percent = percentDownloaded.coerceIn(0f, 100f),
    )
}
