package com.example.mangatoanime.work

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.work.*
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.Flow
import java.io.File
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class WorkScheduler @Inject constructor(@ApplicationContext private val ctx: Context) {
    private val wm get() = WorkManager.getInstance(ctx)
    private val network = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

    /**
     * Las URIs pueden ser cientos (no caben en Data, máx. 10 KB): se guardan en un fichero del job.
     * Se toma permiso persistente para que el Worker pueda leerlas aunque el proceso muera.
     */
    fun enqueueUpload(uris: List<Uri>, sourceLanguage: String): UUID {
        val jobId = UUID.randomUUID()
        val dir = File(ctx.filesDir, "jobs/$jobId").apply { mkdirs() }
        uris.forEach {
            runCatching { ctx.contentResolver.takePersistableUriPermission(it, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
        }
        File(dir, "uris.txt").writeText(uris.joinToString("\n"))
        File(dir, "source_lang.txt").writeText(sourceLanguage)

        val req = OneTimeWorkRequestBuilder<UploadWorker>()
            .setInputData(workDataOf("job_id" to jobId.toString()))
            .setConstraints(network)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
            .addTag("upload")
            .build()
        wm.enqueueUniqueWork("upload_$jobId", ExistingWorkPolicy.KEEP, req)
        return req.id
    }

    fun uploadInfo(id: UUID): Flow<WorkInfo?> = wm.getWorkInfoByIdFlow(id)
    fun cancelUpload(id: UUID) { wm.cancelWorkById(id) }

    /** Red de seguridad si el push FCM no llega (sin Play Services, ahorro de batería agresivo…). */
    fun watchRender(projectId: String) {
        val req = OneTimeWorkRequestBuilder<RenderWatchWorker>()
            .setInputData(workDataOf("project_id" to projectId))
            .setInitialDelay(2, TimeUnit.MINUTES)
            .setConstraints(network)
            .setBackoffCriteria(BackoffPolicy.LINEAR, 2, TimeUnit.MINUTES)
            .addTag("watch")
            .build()
        wm.enqueueUniqueWork("watch_$projectId", ExistingWorkPolicy.REPLACE, req)
    }

    fun cancelWatch(projectId: String) { wm.cancelUniqueWork("watch_$projectId") }

    /** Al cambiar de cuenta: nada de la cuenta anterior debe seguir ejecutándose. */
    fun cancelAccountWork() {
        wm.cancelAllWorkByTag("upload")
        wm.cancelAllWorkByTag("watch")
    }

    fun registerDevice(token: String) {
        val req = OneTimeWorkRequestBuilder<RegisterDeviceWorker>()
            .setInputData(workDataOf("token" to token))
            .setConstraints(network)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .build()
        wm.enqueueUniqueWork("register_device", ExistingWorkPolicy.REPLACE, req)
    }
}
