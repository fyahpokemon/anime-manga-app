package com.example.mangatoanime.work

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import com.example.mangatoanime.data.LibraryRepository
import com.example.mangatoanime.data.ProjectRepository
import com.example.mangatoanime.push.AppForeground
import com.example.mangatoanime.push.Notifications
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject

/** Red de seguridad si el push no llega: mientras el render siga en marcha devuelve retry() (backoff lineal). */
@HiltWorker
class RenderWatchWorker @AssistedInject constructor(
    @Assisted private val ctx: Context,
    @Assisted params: WorkerParameters,
    private val repo: ProjectRepository,
    private val library: LibraryRepository,
) : CoroutineWorker(ctx, params) {

    override suspend fun doWork(): Result {
        val id = inputData.getString("project_id") ?: return Result.failure()
        if (runAttemptCount > 20) return Result.failure()
        val e = runCatching { repo.status(id) }.getOrNull() ?: return Result.retry()
        library.apply(id, e)
        return when (e.status) {
            "completed" -> { if (!AppForeground.isForeground()) Notifications.episodeReady(ctx, id); Result.success() }
            "failed" -> { if (!AppForeground.isForeground()) Notifications.failed(ctx, id, e.error); Result.success() }
            else -> Result.retry()
        }
    }
}
