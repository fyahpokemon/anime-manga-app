package com.example.mangatoanime

import android.app.Application
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.hilt.work.HiltWorkerFactory
import androidx.work.Configuration
import com.example.mangatoanime.data.LocalStore
import com.example.mangatoanime.data.auth.SessionManager
import com.example.mangatoanime.di.AppScope
import com.example.mangatoanime.push.FirebaseCheck
import com.example.mangatoanime.push.Notifications
import com.example.mangatoanime.ui.AppTheme
import com.example.mangatoanime.ui.nav.AppNav
import com.example.mangatoanime.ui.nav.DeepLink
import com.example.mangatoanime.work.WorkScheduler
import com.google.firebase.messaging.FirebaseMessaging
import dagger.hilt.android.AndroidEntryPoint
import dagger.hilt.android.HiltAndroidApp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltAndroidApp
class MangaApp : Application(), Configuration.Provider {
    @Inject lateinit var workerFactory: HiltWorkerFactory
    @Inject lateinit var scheduler: WorkScheduler
    @Inject lateinit var store: LocalStore
    @Inject lateinit var session: SessionManager
    @Inject @AppScope lateinit var scope: CoroutineScope

    // El inicializador por defecto de WorkManager se desactiva en el manifest
    override val workManagerConfiguration: Configuration
        get() = Configuration.Builder().setWorkerFactory(workerFactory).build()

    override fun onCreate() {
        super.onCreate()
        Notifications.createChannels(this)
        scope.launch { session.ensureSession() }         // cuenta de invitado en el primer arranque
        if (FirebaseCheck.available(this)) {
            FirebaseMessaging.getInstance().token.addOnSuccessListener { t ->
                if (t != store.fcmToken) { store.fcmToken = t; scheduler.registerDevice(t) }
            }
        }
    }
}

@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    private val deepLink = MutableStateFlow<DeepLink?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) handle(intent)
        setContent {
            AppTheme {
                val link by deepLink.collectAsState()
                AppNav(deepLink = link, onDeepLinkConsumed = { deepLink.value = null })
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    private fun handle(i: Intent?) {
        val id = i?.getStringExtra(Notifications.EXTRA_PROJECT) ?: return
        deepLink.value = DeepLink(id, i.getStringExtra(Notifications.EXTRA_DEST) ?: "progress")
    }
}
