package com.example.mangatoanime.data.auth

import android.content.Context
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.json.Json
import javax.inject.Inject
import javax.inject.Singleton

/** Tokens y usuario actual, cifrados en disco. Seguro entre hilos (lo usan los hilos de OkHttp). */
@Singleton
class TokenStore @Inject constructor(@ApplicationContext ctx: Context, private val json: Json) {
    private val prefs = ctx.getSharedPreferences("auth", Context.MODE_PRIVATE)
    private val cipher = KeystoreCipher("manga_auth")

    @Volatile var access: String? = read(ACCESS); private set
    @Volatile var refresh: String? = read(REFRESH); private set

    private val _user = MutableStateFlow(read(USER)?.let { runCatching { json.decodeFromString<UserInfo>(it) }.getOrNull() })
    val user: StateFlow<UserInfo?> = _user.asStateFlow()

    @Synchronized
    fun save(t: TokenResponse) {
        prefs.edit()
            .putString(ACCESS, cipher.encrypt(t.accessToken))
            .putString(REFRESH, cipher.encrypt(t.refreshToken))
            .putString(USER, cipher.encrypt(json.encodeToString(UserInfo.serializer(), t.user)))
            .commit()                              // síncrono: un token rotado no puede perderse si el proceso muere
        access = t.accessToken
        refresh = t.refreshToken
        _user.value = t.user
    }

    @Synchronized
    fun clear() {
        prefs.edit().clear().commit()
        access = null
        refresh = null
        _user.value = null
    }

    private fun read(k: String): String? = prefs.getString(k, null)?.let(cipher::decrypt)

    private companion object {
        const val ACCESS = "a"
        const val REFRESH = "r"
        const val USER = "u"
    }
}
