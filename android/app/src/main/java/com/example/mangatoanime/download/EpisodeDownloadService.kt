package com.example.mangatoanime.download

import android.app.Notification
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.offline.Download
import androidx.media3.exoplayer.offline.DownloadManager
import androidx.media3.exoplayer.offline.DownloadNotificationHelper
import androidx.media3.exoplayer.offline.DownloadService
import androidx.media3.exoplayer.scheduler.Scheduler
import androidx.media3.exoplayer.workmanager.WorkManagerScheduler
import com.example.mangatoanime.R
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.android.EntryPointAccessors
import dagger.hilt.components.SingletonComponent

@EntryPoint
@InstallIn(SingletonComponent::class)
interface DownloadsEntryPoint {
    fun downloads(): EpisodeDownloads
}

/**
 * Servicio en primer plano que mantiene vivas las descargas con la app cerrada.
 * Obtiene el DownloadManager por EntryPoint (y no con @AndroidEntryPoint) porque DownloadService
 * solo tiene constructores con parámetros.
 */
@OptIn(UnstableApi::class)
class EpisodeDownloadService : DownloadService(
    NOTIFICATION_ID,
    DEFAULT_FOREGROUND_NOTIFICATION_UPDATE_INTERVAL,
    CHANNEL_ID,
    R.string.channel_downloads,
    0,
) {
    private val episodes by lazy {
        EntryPointAccessors.fromApplication(applicationContext, DownloadsEntryPoint::class.java).downloads()
    }

    override fun getDownloadManager(): DownloadManager = episodes.manager

    /** Reanuda descargas pendientes cuando vuelva la red, aunque el proceso haya muerto. */
    override fun getScheduler(): Scheduler = WorkManagerScheduler(this, "episode_downloads")

    override fun getForegroundNotification(downloads: List<Download>, notMetRequirements: Int): Notification =
        DownloadNotificationHelper(this, CHANNEL_ID).buildProgressNotification(
            this, R.drawable.ic_notification, null, null, downloads, notMetRequirements,
        )

    private companion object {
        const val NOTIFICATION_ID = 2001
        const val CHANNEL_ID = "downloads"
    }
}
