package com.example.mangatoanime.work

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import com.example.mangatoanime.data.LocalStore
import com.example.mangatoanime.data.ProjectRepository
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import java.io.IOException

/**
 * Asocia el token FCM a la cuenta actual (el servidor avisa a todos los dispositivos del usuario).
 * Se encola al rotar el token y al cambiar de cuenta (registro, login, logout).
 */
@HiltWorker
class RegisterDeviceWorker @AssistedInject constructor(
    @Assisted ctx: Context,
    @Assisted params: WorkerParameters,
    private val repo: ProjectRepository,
    private val store: LocalStore,
) : CoroutineWorker(ctx, params) {

    override suspend fun doWork(): Result {
        val token = inputData.getString("token") ?: store.fcmToken ?: return Result.success()
        return try {
            repo.registerDevice(token, null)
            Result.success()
        } catch (e: IOException) {
            Result.retry()
        } catch (e: retrofit2.HttpException) {
            if (e.code() in 500..599 || e.code() == 401) Result.retry() else Result.failure()
        }
    }
}
