package com.example.mangatoanime.data.auth

import com.example.mangatoanime.data.LibraryRepository
import com.example.mangatoanime.data.LocalStore
import com.example.mangatoanime.data.ServerConfig
import com.example.mangatoanime.di.AppScope
import com.example.mangatoanime.download.EpisodeDownloads
import com.example.mangatoanime.work.WorkScheduler
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.HttpException
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Sesión del usuario. La app arranca siempre con una cuenta (invitado si no hay otra), así nadie tiene que
 * registrarse para probarla; registrarse convierte al invitado y conserva sus episodios.
 */
@Singleton
class SessionManager @Inject constructor(
    private val store: TokenStore,
    private val tokens: AuthTokens,
    private val api: AuthApi,
    private val library: LibraryRepository,
    private val downloads: EpisodeDownloads,
    private val scheduler: WorkScheduler,
    private val local: LocalStore,
    private val server: ServerConfig,
    @AppScope private val scope: CoroutineScope,
) {
    val user: StateFlow<UserInfo?> = store.user

    private val _notice = MutableStateFlow<String?>(null)
    /** Aviso para mostrar una vez (p. ej. sesión caducada). */
    val notice: StateFlow<String?> = _notice.asStateFlow()

    init {
        scope.launch {
            tokens.sessionLost.collect { lost ->
                wipeLocal()
                if (lost != null && !lost.guest) _notice.value = "Tu sesión ha caducado. Vuelve a iniciar sesión."
            }
        }
    }

    fun noticeShown() { _notice.value = null }

    /** Crea la cuenta de invitado si aún no hay sesión. null si el servidor no responde. */
    suspend fun ensureSession(): String? = withContext(Dispatchers.IO) { tokens.accessTokenBlocking() }

    /**
     * Cambia de servidor. Las cuentas son de cada servidor: se cierra la sesión local, se borra lo descargado
     * del anterior y se crea una sesión de invitado en el nuevo.
     */
    suspend fun switchServer(url: String) {
        if (url == server.url.value && store.access != null) return
        store.clear()
        wipeLocal()
        server.set(url)
        ensureSession()
        afterAccountChange()
    }

    suspend fun register(email: String, password: String) {
        authCall { auth -> api.register(auth, Credentials(email.trim(), password)) }
        afterAccountChange()
    }

    suspend fun login(email: String, password: String) {
        authCall { auth -> api.login(auth, Credentials(email.trim(), password)) }
        afterAccountChange()
    }

    /** Cierra sesión en el servidor, borra todo lo local (episodios, descargas) y vuelve a modo invitado. */
    suspend fun logout() {
        store.refresh?.let { rt -> runCatching { api.logout(RefreshRequest(rt)) } }
        store.clear()
        wipeLocal()
        ensureSession()
        afterAccountChange()
    }

    /**
     * Llama a register/login con el token del invitado actual (para conservar sus episodios).
     * Si ese token caducó, lo renueva una vez y repite.
     */
    private suspend fun authCall(call: suspend (String?) -> TokenResponse) = withContext(Dispatchers.IO) {
        val current = tokens.accessTokenBlocking()
        val result = try {
            call(current?.let { "Bearer $it" })
        } catch (e: HttpException) {
            if (e.code() != 401 || current == null) throw e
            call(tokens.refreshBlocking(current)?.let { "Bearer $it" })
        }
        store.save(result)
    }

    private suspend fun afterAccountChange() {
        local.fcmToken?.let(scheduler::registerDevice)        // los avisos deben llegar a la cuenta nueva
        library.refresh()
    }

    private suspend fun wipeLocal() {
        scheduler.cancelAccountWork()
        local.activeUploadId = null
        runCatching { downloads.removeAll() }
        library.clearLocal()
    }
}
