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

    var activeUploadId: String?
        get() = p.getString("upload", null)
        set(v) = p.edit().putString("upload", v).apply()
}
