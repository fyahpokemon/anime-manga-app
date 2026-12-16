package com.example.mangatoanime.push

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ProcessLifecycleOwner
import com.example.mangatoanime.MainActivity
import com.example.mangatoanime.R
import com.google.firebase.FirebaseApp

/** Firebase es opcional: sin google-services.json no hay FirebaseApp y getInstance() lanzaría. */
object FirebaseCheck {
    fun available(ctx: Context): Boolean = runCatching { FirebaseApp.initializeApp(ctx) != null }.getOrDefault(false)
}

object AppForeground {
    fun isForeground() = ProcessLifecycleOwner.get().lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)
}

object Notifications {
    const val CH_UPLOAD = "upload"
    const val CH_RENDER = "render"
    const val ID_UPLOAD = 1001
    const val EXTRA_PROJECT = "project_id"
    const val EXTRA_DEST = "destination"          // "voices" | "progress"
    private const val ACCENT = 0xFFFF4D8D.toInt()

    fun createChannels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CH_UPLOAD, "Subidas", NotificationManager.IMPORTANCE_LOW))
        nm.createNotificationChannel(NotificationChannel(CH_RENDER, "Episodios", NotificationManager.IMPORTANCE_DEFAULT))
    }

    fun uploading(ctx: Context, done: Int, total: Int): Notification =
        NotificationCompat.Builder(ctx, CH_UPLOAD)
            .setSmallIcon(R.drawable.ic_notification).setColor(ACCENT)
            .setContentTitle("Subiendo manga")
            .setContentText(if (total > 0) "$done de $total páginas" else "Preparando páginas…")
            .setProgress(total, done, total == 0)
            .setOngoing(true).setOnlyAlertOnce(true).build()

    @SuppressLint("MissingPermission")
    fun show(ctx: Context, projectId: String, title: String, text: String, destination: String) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        val id = (projectId + destination).hashCode()
        val intent = Intent(ctx, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(EXTRA_PROJECT, projectId); putExtra(EXTRA_DEST, destination)
        }
        val pi = PendingIntent.getActivity(ctx, id, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(ctx, CH_RENDER)
            .setSmallIcon(R.drawable.ic_notification).setColor(ACCENT)
            .setContentTitle(title).setContentText(text)
            .setContentIntent(pi).setAutoCancel(true).build()
        NotificationManagerCompat.from(ctx).notify(id, n)   // mismo id => reemplaza, no duplica
    }

    fun scriptReady(ctx: Context, projectId: String) =
        show(ctx, projectId, "Guion listo", "Revisa los personajes y asigna sus voces", "voices")

    fun episodeReady(ctx: Context, projectId: String) =
        show(ctx, projectId, "¡Tu episodio está listo!", "Toca para verlo", "progress")

    fun failed(ctx: Context, projectId: String, reason: String?) =
        show(ctx, projectId, "No se pudo generar el episodio", reason ?: "Inténtalo de nuevo", "progress")
}
