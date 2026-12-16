package com.example.mangatoanime.work

import android.content.Context
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import androidx.hilt.work.HiltWorker
import androidx.work.CoroutineWorker
import androidx.work.ForegroundInfo
import androidx.work.WorkInfo
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import com.example.mangatoanime.data.LibraryRepository
import com.example.mangatoanime.data.LocalStore
import com.example.mangatoanime.data.PageExtractor
import com.example.mangatoanime.data.ProjectRepository
import com.example.mangatoanime.data.UploadHttpException
import com.example.mangatoanime.domain.Phase
import com.example.mangatoanime.push.FirebaseCheck
import com.example.mangatoanime.push.Notifications
import com.google.firebase.messaging.FirebaseMessaging
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.File
import java.io.IOException

/** Estado persistente del job: permite reanudar sin repetir extracción, creación ni páginas ya subidas. */
@Serializable
data class UploadManifest(
    val title: String = "",
    val pages: List<String> = emptyList(),
    val projectId: String? = null,
    val uploadUrls: List<String> = emptyList(),
    val uploaded: Set<Int> = emptySet(),
) {
    fun save(f: File) {
        val tmp = File(f.parentFile, f.name + ".tmp")
        tmp.writeText(Json.encodeToString(this))
        tmp.renameTo(f)
    }

    companion object {
        fun load(f: File): UploadManifest =
            if (f.exists()) runCatching { Json.decodeFromString<UploadManifest>(f.readText()) }.getOrDefault(UploadManifest())
            else UploadManifest()
    }
}

@HiltWorker
class UploadWorker @AssistedInject constructor(
    @Assisted private val ctx: Context,
    @Assisted params: WorkerParameters,
    private val extractor: PageExtractor,
    private val repo: ProjectRepository,
    private val library: LibraryRepository,
    private val store: LocalStore,
) : CoroutineWorker(ctx, params) {

    override suspend fun getForegroundInfo() = foreground(0, 0)

    private fun foreground(done: Int, total: Int): ForegroundInfo {
        val n = Notifications.uploading(ctx, done, total)
        return if (Build.VERSION.SDK_INT >= 29)
            ForegroundInfo(Notifications.ID_UPLOAD, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        else ForegroundInfo(Notifications.ID_UPLOAD, n)
    }

    override suspend fun doWork(): Result {
        val jobId = inputData.getString("job_id") ?: return Result.failure()
        val dir = File(ctx.filesDir, "jobs/$jobId")
        val pagesDir = File(dir, "pages")
        val mf = File(dir, "manifest.json")
        runCatching { setForeground(foreground(0, 0)) }   // si el sistema lo impide, sigue como trabajo normal
        var pid: String? = UploadManifest.load(mf).projectId

        val result = try {
            var m = UploadManifest.load(mf)

            if (m.pages.isEmpty()) {                      // 1) extraer páginas a almacenamiento persistente
                setProgress(workDataOf("done" to 0, "total" to 0))
                val uris = File(dir, "uris.txt").readLines().filter { it.isNotBlank() }.map(Uri::parse)
                val files = extractor.extract(uris, pagesDir)
                if (files.isEmpty()) return fail("No se encontraron páginas")
                m = m.copy(title = extractor.titleFor(uris), pages = files.map { it.name }).also { it.save(mf) }
            }

            if (m.projectId == null) {                    // 2) crear proyecto (una sola vez)
                val lang = File(dir, "source_lang.txt").takeIf { it.exists() }?.readText()?.trim().orEmpty()
                val p = repo.createProject(m.pages.size, m.title, lang, fcmToken())
                m = m.copy(projectId = p.projectId, uploadUrls = p.uploadUrls).also { it.save(mf) }
            }
            pid = m.projectId!!
            val thumb = extractor.saveThumbnail(File(pagesDir, m.pages.first()), File(ctx.filesDir, "thumbs/$pid.jpg"))
            library.add(pid, m.title, thumb?.path)

            m = try {                                     // 3) subir solo lo que falta
                uploadMissing(m, pagesDir, mf)
            } catch (e: UploadHttpException) {
                if (e.code != 403) throw e
                // URLs prefirmadas caducadas (reanudación horas después): se piden nuevas una vez
                val fresh = UploadManifest.load(mf).copy(uploadUrls = repo.refreshUploadUrls(pid)).also { it.save(mf) }
                uploadMissing(fresh, pagesDir, mf)
            }

            library.setPhase(pid, Phase.ANALYZING)
            dir.deleteRecursively()
            Result.success(workDataOf("project_id" to pid))
        } catch (e: UploadHttpException) {
            httpResult(e.code, e.message)
        } catch (e: retrofit2.HttpException) {
            httpResult(e.code(), e.message())
        } catch (e: IOException) {
            retryOrFail("Sin conexión estable")
        } catch (e: CancellationException) {
            // Cancelada por el usuario (no parada temporal del sistema, que se reintenta): marcarla en la biblioteca
            if (stopReason == WorkInfo.STOP_REASON_CANCELLED_BY_APP) {
                pid?.let { withContext(NonCancellable) { library.setPhase(it, Phase.FAILED, 0, "Subida cancelada") } }
            }
            throw e
        } catch (e: Exception) {                         // p. ej. SecurityException si se perdió el permiso de la URI
            fail((e.message ?: e.javaClass.simpleName))
        }
        if (failedPermanently) {
            pid?.let { library.setPhase(it, Phase.FAILED, 0, "Subida incompleta: bórralo e impórtalo de nuevo") }
        }
        return result
    }

    private var failedPermanently = false

    private fun fail(reason: String): Result {
        failedPermanently = true
        return Result.failure(workDataOf("error" to reason))
    }

    private suspend fun fcmToken(): String? {
        store.fcmToken?.let { return it }
        if (!FirebaseCheck.available(ctx)) return null
        return runCatching { FirebaseMessaging.getInstance().token.await() }.getOrNull()?.also { store.fcmToken = it }
    }

    private suspend fun uploadMissing(m0: UploadManifest, pagesDir: File, mf: File): UploadManifest {
        var m = m0
        val total = m0.pages.size
        val mutex = Mutex()
        val gate = Semaphore(4)
        setProgress(workDataOf("done" to m.uploaded.size, "total" to total))
        coroutineScope {
            m0.pages.indices.filter { it !in m0.uploaded }.map { i ->
                async {
                    gate.withPermit {
                        repo.uploadPage(m0.uploadUrls[i], File(pagesDir, m0.pages[i]))
                        mutex.withLock {
                            m = m.copy(uploaded = m.uploaded + i).also { it.save(mf) }
                            val done = m.uploaded.size
                            setProgress(workDataOf("done" to done, "total" to total))
                            runCatching { setForeground(foreground(done, total)) }
                            m.projectId?.let { library.setPhase(it, Phase.UPLOADING, 100 * done / total) }
                        }
                    }
                }
            }.awaitAll()
        }
        return m
    }

    private fun httpResult(code: Int, msg: String?): Result =
        if (code in 500..599 || code == 408 || code == 429) retryOrFail("Servidor ocupado ($code)")
        else fail("Error $code: ${msg.orEmpty()}")

    private fun retryOrFail(reason: String): Result =
        if (runAttemptCount >= 8) fail(reason) else Result.retry()
}
