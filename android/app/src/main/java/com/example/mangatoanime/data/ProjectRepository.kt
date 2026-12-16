package com.example.mangatoanime.data

import com.example.mangatoanime.domain.*
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.asRequestBody
import retrofit2.HttpException
import java.io.File
import javax.inject.Inject
import javax.inject.Singleton

class UploadHttpException(val code: Int) : Exception("Upload HTTP $code")

@Singleton
class ProjectRepository @Inject constructor(
    private val api: MangaApi,
    private val client: OkHttpClient,
    private val json: Json,
    private val server: ServerConfig,
) {
    suspend fun createProject(pageCount: Int, title: String, sourceLanguage: String, fcmToken: String?) =
        api.createProject(CreateProjectRequest(pageCount, title = title.take(120), sourceLanguage = sourceLanguage, fcmToken = fcmToken))
            .let { it.copy(uploadUrls = it.uploadUrls.map(server::resolve)) }

    suspend fun refreshUploadUrls(id: String) = api.refreshUploadUrls(id).uploadUrls.map(server::resolve)

    /** PUT a una URL prefirmada. Lanza UploadHttpException si el servidor responde != 2xx. */
    suspend fun uploadPage(url: String, file: File) = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(url).put(file.asRequestBody("image/jpeg".toMediaType())).build()
        client.newCall(req).execute().use { if (!it.isSuccessful) throw UploadHttpException(it.code) }
    }

    suspend fun registerDevice(token: String, projectId: String?) =
        api.registerDevice(DeviceRequest(token, projectId))

    suspend fun status(id: String) = api.status(id).resolved()

    private fun ProgressEvent.resolved() = copy(previewUrl = server.resolveOrNull(previewUrl))
    suspend fun script(id: String) = api.script(id)
    suspend fun retry(id: String) = api.retry(id)

    suspend fun saveAndStart(
        id: String,
        characters: List<Character>,
        dialogues: List<Dialogue>,
        level: String,
        languages: List<String>,
        music: Boolean,
    ) {
        api.saveScript(id, ScriptResponse(Phase.REVIEW, characters, dialogues))
        api.start(id, StartRequest(languages, music, level, characters.associate { it.id to it.voice }))
    }

    suspend fun resultUrl(id: String) = server.resolve(api.result(id).url)

    /** WebSocket primero; si falla o se corta antes de terminar, cae a polling cada 3 s. */
    fun observe(id: String): Flow<ProgressEvent> = flow {
        var terminal = false
        try {
            socket(id).collect { emit(it); if (it.isTerminal) terminal = true }
        } catch (e: Exception) {
            if (e is CancellationException) throw e
        }
        if (!terminal) emitAll(polling(id))
    }

    private fun socket(id: String): Flow<ProgressEvent> = callbackFlow {
        val ws = client.newWebSocket(
            Request.Builder().url(server.resolve("v1/projects/$id/events")).build(),   // OkHttp pasa a ws:// solo
            object : WebSocketListener() {
                override fun onMessage(webSocket: WebSocket, text: String) {
                    runCatching { json.decodeFromString<ProgressEvent>(text) }.onSuccess { trySend(it.resolved()) }
                }
                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { close(t) }
                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { close() }
            },
        )
        awaitClose { ws.cancel() }
    }

    private fun polling(id: String): Flow<ProgressEvent> = flow {
        while (true) {
            try {
                val e = status(id)
                emit(e)
                if (e.isTerminal) break
            } catch (e: HttpException) {
                if (e.code() == 404) {            // antes: bucle infinito contra un proyecto borrado
                    emit(ProgressEvent(phase = Phase.FAILED, status = "failed", error = "El episodio ya no existe"))
                    break
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // error de red: se reintenta en el siguiente ciclo
            }
            delay(3_000)
        }
    }
}
