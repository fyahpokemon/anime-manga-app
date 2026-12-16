package com.example.mangatoanime.data.auth

import retrofit2.Call
import retrofit2.http.Body
import retrofit2.http.Header
import retrofit2.http.POST

/**
 * Endpoints de sesión. Van por un cliente HTTP "desnudo" (sin interceptor ni authenticator):
 * así renovar el token nunca dispara otra renovación, y no hay dependencias circulares en DI.
 * Los métodos `Call` se usan de forma bloqueante desde los hilos de OkHttp.
 */
interface AuthApi {
    @POST("v1/auth/guest") fun guest(): Call<TokenResponse>
    @POST("v1/auth/refresh") fun refresh(@Body body: RefreshRequest): Call<TokenResponse>

    /** Con el token de un invitado, convierte esa cuenta (conserva sus episodios). */
    @POST("v1/auth/register")
    suspend fun register(@Header("Authorization") auth: String?, @Body body: Credentials): TokenResponse

    /** Con el token de un invitado, sus episodios pasan a la cuenta. */
    @POST("v1/auth/login")
    suspend fun login(@Header("Authorization") auth: String?, @Body body: Credentials): TokenResponse

    @POST("v1/auth/logout") suspend fun logout(@Body body: RefreshRequest)
}
