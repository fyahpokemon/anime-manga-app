package com.example.mangatoanime.data.auth

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow
import okhttp3.Authenticator
import okhttp3.Interceptor
import okhttp3.Request
import okhttp3.Response
import okhttp3.Route
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Obtención y renovación de tokens, pensada para los hilos de OkHttp (bloqueante y sincronizada:
 * si diez peticiones reciben 401 a la vez, solo una renueva y las demás reutilizan el token nuevo).
 */
@Singleton
class AuthTokens @Inject constructor(
    private val store: TokenStore,
    private val api: AuthApi,
) {
    private val lock = Any()
    private val _sessionLost = MutableSharedFlow<UserInfo?>(extraBufferCapacity = 1)
    /** Emite el usuario cuya sesión se perdió (refresh rechazado por el servidor). */
    val sessionLost: SharedFlow<UserInfo?> = _sessionLost.asSharedFlow()

    /** Token de acceso actual; si aún no hay sesión, crea una cuenta de invitado. */
    fun accessTokenBlocking(): String? = synchronized(lock) { store.access ?: createGuest() }

    /** Renueva tras un 401 del token [failed]. Devuelve el token válido o null si la sesión ya no sirve. */
    fun refreshBlocking(failed: String?): String? = synchronized(lock) {
        val current = store.access
        if (current != null && current != failed) return current        // otro hilo ya renovó
        val rt = store.refresh ?: return null
        val resp = try {
            api.refresh(RefreshRequest(rt)).execute()
        } catch (e: IOException) {
            return null                                                   // sin red: no es motivo para cerrar sesión
        }
        when {
            resp.isSuccessful -> resp.body()?.also(store::save)?.accessToken
            resp.code() == 401 -> {
                val lost = store.user.value
                store.clear()
                _sessionLost.tryEmit(lost)
                null
            }
            else -> null
        }
    }

    private fun createGuest(): String? = try {
        api.guest().execute().body()?.also(store::save)?.accessToken
    } catch (e: IOException) {
        null
    }
}

/** Añade el Bearer solo a peticiones a nuestra API (nunca a URLs prefirmadas de S3/R2). */
class AuthInterceptor(private val tokens: AuthTokens, private val apiHost: () -> String) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val req = chain.request()
        if (req.url.host != apiHost() || req.url.encodedPath.startsWith("/v1/uploads/") ||
            req.url.encodedPath.startsWith("/v1/files/")
        ) return chain.proceed(req)
        val token = tokens.accessTokenBlocking() ?: return chain.proceed(req)
        return chain.proceed(req.newBuilder().header("Authorization", "Bearer $token").build())
    }
}

/** Ante un 401, renueva el token una vez y repite la petición. */
class TokenAuthenticator(private val tokens: AuthTokens) : Authenticator {
    override fun authenticate(route: Route?, response: Response): Request? {
        val sent = response.request.header("Authorization")?.removePrefix("Bearer ") ?: return null
        if (priorCount(response) >= 2) return null                         // ya se reintentó: no entrar en bucle
        val fresh = tokens.refreshBlocking(sent) ?: return null
        return response.request.newBuilder().header("Authorization", "Bearer $fresh").build()
    }

    private fun priorCount(r: Response): Int {
        var n = 1
        var p = r.priorResponse
        while (p != null) { n++; p = p.priorResponse }
        return n
    }
}
