package com.example.mangatoanime.ui.nav

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.navigation.NavHostController
import androidx.navigation.compose.*
import com.example.mangatoanime.data.db.ProjectEntity
import com.example.mangatoanime.domain.Phase
import com.example.mangatoanime.ui.account.AccountScreen
import com.example.mangatoanime.ui.importer.ImportScreen
import com.example.mangatoanime.ui.library.LibraryScreen
import com.example.mangatoanime.ui.player.PlayerScreen
import com.example.mangatoanime.ui.progress.ProgressScreen
import com.example.mangatoanime.ui.server.ServerScreen
import com.example.mangatoanime.ui.voices.VoicesScreen

data class DeepLink(val projectId: String, val destination: String)   // destination: voices | progress

private const val HOME = "library"

/** Navega a una pantalla de un episodio dejando siempre la biblioteca debajo. */
private fun NavHostController.openProject(route: String) = navigate(route) {
    popUpTo(HOME)
    launchSingleTop = true
}

private fun routeFor(p: ProjectEntity) = when (p.phase) {
    Phase.UPLOADING -> "import"                                  // la pantalla se reengancha a la subida en curso
    Phase.ANALYZING, Phase.REVIEW -> "voices/${p.id}"
    Phase.COMPLETED -> "player/${p.id}"                          // directo: funciona sin conexión si está descargado
    else -> "progress/${p.id}"                                   // rendering y failed (-> reintentar)
}

@Composable
fun AppNav(deepLink: DeepLink?, onDeepLinkConsumed: () -> Unit) {
    val nav = rememberNavController()
    val ctx = LocalContext.current

    // Android 13+: sin este permiso las notificaciones se descartan en silencio.
    val askNotif = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) askNotif.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    LaunchedEffect(deepLink) {
        deepLink?.let {
            nav.openProject("${it.destination}/${it.projectId}")
            onDeepLinkConsumed()
        }
    }

    NavHost(nav, startDestination = HOME) {
        composable(HOME) {
            LibraryScreen(
                onNew = { nav.navigate("import") },
                onOpen = { nav.navigate(routeFor(it)) },
                onAccount = { nav.navigate("account") },
                onServer = { nav.navigate("server") },
            )
        }
        composable("account") {
            AccountScreen(onBack = { nav.popBackStack() }, onServer = { nav.navigate("server") })
        }
        composable("server") {
            ServerScreen(onBack = { nav.popBackStack() })
        }
        composable("import") {
            ImportScreen(onProjectCreated = { nav.openProject("voices/$it") }, onBack = { nav.popBackStack() })
        }
        composable("voices/{projectId}") {
            VoicesScreen(onStarted = { id -> nav.openProject("progress/$id") }, onBack = { nav.popBackStack() })
        }
        composable("progress/{projectId}") {
            ProgressScreen(
                onDone = { id -> nav.openProject("player/$id") },
                onNeedsReview = { id -> nav.openProject("voices/$id") },
                onBack = { nav.popBackStack() },
            )
        }
        composable("player/{projectId}") {
            PlayerScreen(onBack = { nav.popBackStack() })
        }
    }
}
