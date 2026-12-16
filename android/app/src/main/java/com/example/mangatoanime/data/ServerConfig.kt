package com.example.mangatoanime.data

import android.content.Context
import com.example.mangatoanime.BuildConfig
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Interceptor
import okhttp3.Response
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Dirección del servidor, configurable desde la app (Cuenta → Servidor) sin recompilar:
 * el emulador usa http://10.0.2.2:8000; un móvil en la wifi de casa, la IP del ordenador (http://192.168.x.x:8000).
 *
 * Retrofit se construye contra una dirección de relleno ([PLACEHOLDER]) y [RewriteInterceptor] la cambia por la
 * actual en cada petición, así cambiar de servidor no exige recrear los clientes.
 */
@Singleton
class ServerConfig @Inject constructor(@ApplicationContext ctx: Context) {
    private val prefs = ctx.getSharedPreferences("server", Context.MODE_PRIVATE)
    private val _url = MutableStateFlow(prefs.getString(KEY, null) ?: BuildConfig.API_BASE_URL)
    val url: StateFlow<String> = _url.asStateFlow()

    /** true si el usuario ya eligió servidor (para no insistir con el aviso de configuración). */
    val isCustomized: Boolean get() = prefs.contains(KEY)

    val base: HttpUrl get() = _url.value.toHttpUrl()

    fun set(url: String) {
        prefs.edit().putString(KEY, url).commit()
        _url.value = url
    }

    /** Completa las URLs relativas que devuelve el servidor (subidas, vídeo, miniaturas...). */
    fun resolve(url: String): String =
        if (url.startsWith("http://") || url.startsWith("https://")) url
        else base.resolve(url.removePrefix("/"))?.toString() ?: url

    fun resolveOrNull(url: String?): String? = url?.let(::resolve)

    companion object {
        const val PLACEHOLDER = "http://server.invalid/"
        private const val KEY = "url"

        /** "192.168.1.50:8000" -> "http://192.168.1.50:8000/". null si no es una dirección válida. */
        fun normalize(input: String): String? {
            var s = input.trim()
            if (s.isEmpty()) return null
            if (!s.startsWith("http://") && !s.startsWith("https://")) s = "http://$s"
            val u = s.toHttpUrlOrNull() ?: return null
            return u.newBuilder().query(null).fragment(null).build().toString().let { if (it.endsWith("/")) it else "$it/" }
        }
    }
}

/** Sustituye la dirección de relleno por la del servidor configurado (conserva ruta y parámetros). */
class RewriteInterceptor(private val config: ServerConfig) : Interceptor {
    private val placeholderHost = ServerConfig.PLACEHOLDER.toHttpUrl().host

    override fun intercept(chain: Interceptor.Chain): Response {
        val req = chain.request()
        if (req.url.host != placeholderHost) return chain.proceed(req)
        val relative = req.url.toString().substringAfter(ServerConfig.PLACEHOLDER)
        val target = config.base.resolve(relative) ?: return chain.proceed(req)
        return chain.proceed(req.newBuilder().url(target).build())
    }
}
