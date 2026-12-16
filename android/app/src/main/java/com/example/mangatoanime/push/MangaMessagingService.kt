package com.example.mangatoanime.push

import com.example.mangatoanime.data.LibraryRepository
import com.example.mangatoanime.data.LocalStore
import com.example.mangatoanime.di.AppScope
import com.example.mangatoanime.domain.Phase
import com.example.mangatoanime.work.WorkScheduler
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * El backend envía mensajes de solo datos (sin bloque "notification") para que onMessageReceived
 * se ejecute siempre y la app decida cómo mostrarlos.
 * data: { type: script_ready | episode_ready | failed, project_id, error? }
 */
@AndroidEntryPoint
class MangaMessagingService : FirebaseMessagingService() {
    @Inject lateinit var scheduler: WorkScheduler
    @Inject lateinit var store: LocalStore
    @Inject lateinit var library: LibraryRepository
    @Inject @AppScope lateinit var scope: CoroutineScope

    override fun onNewToken(token: String) {
        store.fcmToken = token
        scheduler.registerDevice(token)       // reintentos garantizados por WorkManager
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val id = message.data["project_id"] ?: return
        val error = message.data["error"]
        val inForeground = AppForeground.isForeground()   // con la app abierta, la UI ya reacciona sola
        when (message.data["type"]) {
            "script_ready" -> {
                scope.launch { library.setPhase(id, Phase.REVIEW) }
                if (!inForeground) Notifications.scriptReady(this, id)
            }
            "episode_ready" -> {
                scheduler.cancelWatch(id)
                scope.launch { library.setPhase(id, Phase.COMPLETED, 100) }
                if (!inForeground) Notifications.episodeReady(this, id)
            }
            "failed" -> {
                scheduler.cancelWatch(id)
                scope.launch { library.setPhase(id, Phase.FAILED, 0, error) }
                if (!inForeground) Notifications.failed(this, id, error)
            }
        }
    }
}
