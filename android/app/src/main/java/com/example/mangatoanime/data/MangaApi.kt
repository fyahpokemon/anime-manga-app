package com.example.mangatoanime.data

import com.example.mangatoanime.domain.*
import retrofit2.http.*

interface MangaApi {
    @GET("v1/projects") suspend fun listProjects(): List<ProjectSummary>
    @POST("v1/projects") suspend fun createProject(@Body body: CreateProjectRequest): CreateProjectResponse
    @POST("v1/projects/{id}/upload-urls") suspend fun refreshUploadUrls(@Path("id") id: String): CreateProjectResponse
    @GET("v1/projects/{id}") suspend fun status(@Path("id") id: String): ProgressEvent
    @GET("v1/projects/{id}/script") suspend fun script(@Path("id") id: String): ScriptResponse
    @PATCH("v1/projects/{id}/script") suspend fun saveScript(@Path("id") id: String, @Body body: ScriptResponse)
    @POST("v1/projects/{id}/start") suspend fun start(@Path("id") id: String, @Body body: StartRequest)
    @POST("v1/projects/{id}/retry") suspend fun retry(@Path("id") id: String)
    @GET("v1/projects/{id}/result") suspend fun result(@Path("id") id: String): ResultResponse
    @DELETE("v1/projects/{id}") suspend fun delete(@Path("id") id: String)
    @POST("v1/devices") suspend fun registerDevice(@Body body: DeviceRequest)
}
