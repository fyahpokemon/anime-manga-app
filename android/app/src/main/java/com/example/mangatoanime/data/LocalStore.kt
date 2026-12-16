package com.example.mangatoanime.data

import android.content.Context
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton

/** Valores sueltos que deben sobrevivir a la muerte del proceso (el historial va en Room). */
@Singleton
class LocalStore @Inject constructor(@ApplicationContext ctx: Context) {
    private val p = ctx.getSharedPreferences("manga", Context.MODE_PRIVATE)

    var fcmToken: String?
        get() = p.getString("fcm", null)
        set(v) = p.edit().putString("fcm", v).apply()

    /** Idioma de audio preferido en el reproductor (ISO 639-1); null = el principal del episodio. */
    var audioLanguage: String?
        get() = p.getString("audio_lang", null)
        set(v) = p.edit().putString("audio_lang", v).apply()

    /** Idioma de subtítulos preferido; null = subtítulos desactivados. */
    var subtitleLanguage: String?
        get() = p.getString("sub_lang", null)
        set(v) = p.edit().putString("sub_lang", v).apply()

    /** Último idioma del texto del manga elegido al importar. */
    var sourceLanguage: String
        get() = p.getString("source_lang", null) ?: "ja"
        set(v) = p.edit().putString("source_lang", v).apply()

    var activeUploadId: String?
        get() = p.getString("upload", null)
        set(v) = p.edit().putString("upload", v).apply()
}
