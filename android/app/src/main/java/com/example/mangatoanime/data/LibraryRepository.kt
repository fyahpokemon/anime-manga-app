package com.example.mangatoanime.data

import android.content.Context
import com.example.mangatoanime.data.db.ProjectDao
import com.example.mangatoanime.data.db.ProjectEntity
import com.example.mangatoanime.domain.Phase
import com.example.mangatoanime.domain.ProgressEvent
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.Flow
import retrofit2.HttpException
import java.io.File
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Biblioteca de episodios. La fuente de verdad es la cuenta en el servidor (GET /v1/projects);
 * Room es la caché que permite abrir la app y ver lo descargado sin conexión.
 */
@Singleton
class LibraryRepository @Inject constructor(
    @ApplicationContext private val ctx: Context,
    private val dao: ProjectDao,
    private val api: MangaApi,
    private val server: ServerConfig,
) {
    val projects: Flow<List<ProjectEntity>> = dao.observeAll()

    suspend fun get(id: String) = dao.get(id)

    suspend fun add(id: String, title: String, thumbPath: String?) {
        if (dao.get(id) == null) dao.upsert(ProjectEntity(id, title, thumbPath, phase = Phase.UPLOADING))
    }

    suspend fun setPhase(id: String, phase: String, progress: Int = 0, error: String? = null) =
        dao.updateStatus(id, phase, progress, error)

    suspend fun apply(id: String, e: ProgressEvent) {
        val phase = when (e.status) {
            "completed" -> Phase.COMPLETED
            "failed" -> Phase.FAILED
            else -> e.phase
        }
        dao.updateStatus(id, phase, e.progress, e.error)
    }

    suspend fun activeIds() = dao.activeIds()

    /**
     * Sincroniza con la cuenta: añade los episodios creados en otros dispositivos, actualiza estados y
     * quita los que ya no existen. Sin red no toca nada (se sigue viendo la última copia).
     * Devuelve false si no se pudo contactar con el servidor.
     */
    suspend fun refresh(): Boolean {
        val remote = try {
            api.listProjects()
        } catch (e: HttpException) {
            return true                          // el servidor respondió (con error): hay conexión
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            return false
        }
        val ids = remote.map { it.id }.toSet()
        remote.forEach { s ->
            val local = dao.get(s.id)
            dao.upsert(
                ProjectEntity(
                    id = s.id,
                    title = local?.title?.takeIf { it.isNotBlank() } ?: s.title,
                    thumbPath = local?.thumbPath,
                    thumbUrl = server.resolveOrNull(s.thumbUrl),
                    // Mientras se sube, el estado local (progreso de subida) es más preciso que el del servidor
                    phase = if (local?.phase == Phase.UPLOADING && s.phase == Phase.UPLOADING) local.phase else s.phase,
                    progress = if (local?.phase == Phase.UPLOADING) local.progress else s.progress,
                    error = s.error,
                    createdAt = local?.createdAt ?: (s.createdAt * 1000).toLong(),
                ),
            )
        }
        dao.getAll().filter { it.id !in ids }.forEach { gone ->
            gone.thumbPath?.let { File(it).delete() }
            dao.delete(gone.id)
        }
        return true
    }

    /** Borra en el servidor (si sigue existiendo) y en local. */
    suspend fun delete(id: String) {
        try {
            api.delete(id)
        } catch (e: HttpException) {
            if (e.code() != 404) throw e
        }
        dao.get(id)?.thumbPath?.let { File(it).delete() }
        dao.delete(id)
    }

    /** Al cerrar sesión o perderla: nada de la cuenta anterior queda en el dispositivo. */
    suspend fun clearLocal() {
        dao.clear()
        File(ctx.filesDir, "thumbs").deleteRecursively()
    }
}
