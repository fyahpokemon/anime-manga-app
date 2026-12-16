package com.example.mangatoanime.di

import com.example.mangatoanime.BuildConfig
import com.example.mangatoanime.data.MangaApi
import com.example.mangatoanime.data.auth.AuthApi
import com.example.mangatoanime.data.auth.AuthInterceptor
import com.example.mangatoanime.data.auth.AuthTokens
import com.example.mangatoanime.data.auth.TokenAuthenticator
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.util.concurrent.TimeUnit
import javax.inject.Named
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object NetworkModule {

    @Provides @Singleton fun json() = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    /** Cliente sin autenticación: endpoints de sesión. Comparte pool de conexiones con el principal. */
    @Provides @Singleton @Named("bare")
    fun bareClient(): OkHttpClient = OkHttpClient.Builder()
        .readTimeout(30, TimeUnit.SECONDS)
        .build()

    @Provides @Singleton
    fun authApi(@Named("bare") client: OkHttpClient, json: Json): AuthApi = retrofit(client, json).create(AuthApi::class.java)

    @Provides @Singleton
    fun client(@Named("bare") bare: OkHttpClient, tokens: AuthTokens): OkHttpClient = bare.newBuilder()
        .addInterceptor(AuthInterceptor(tokens, BuildConfig.API_BASE_URL.toHttpUrl().host))
        .authenticator(TokenAuthenticator(tokens))
        .pingInterval(20, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(120, TimeUnit.SECONDS)
        .build()

    @Provides @Singleton
    fun api(client: OkHttpClient, json: Json): MangaApi = retrofit(client, json).create(MangaApi::class.java)

    @Provides @Named("wsBaseUrl") fun ws(): String = BuildConfig.WS_BASE_URL

    private fun retrofit(client: OkHttpClient, json: Json) = Retrofit.Builder()
        .baseUrl(BuildConfig.API_BASE_URL).client(client)
        .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
        .build()
}
