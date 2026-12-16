package com.example.mangatoanime.domain

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class CreateProjectRequest(
    @SerialName("page_count") val pageCount: Int,
    @SerialName("content_type") val contentType: String = "image/jpeg",
    val title: String = "",
    @SerialName("fcm_token") val fcmToken: String? = null,
)

/** Elemento de GET /v1/projects: los episodios de la cuenta, para sincronizar la biblioteca. */
@Serializable
data class ProjectSummary(
    val id: String,
    val title: String,
    val phase: String,
    val progress: Int = 0,
    val error: String? = null,
    @SerialName("created_at") val createdAt: Double = 0.0,
    @SerialName("thumb_url") val thumbUrl: String? = null,
)

/** También es la respuesta de POST /upload-urls (URLs prefirmadas renovadas). */
@Serializable
data class CreateProjectResponse(
    @SerialName("project_id") val projectId: String,
    @SerialName("upload_urls") val uploadUrls: List<String>,
)

@Serializable
data class DeviceRequest(
    val token: String,
    @SerialName("project_id") val projectId: String? = null,
)

@Serializable
data class VoiceProfile(
    val gender: String = "neutral",   // male | female | neutral
    val tone: String = "calm",        // calm | energetic | deep | soft
    val pitch: Float = 0.5f,          // 0..1
)

@Serializable
data class Character(
    val id: String,
    val name: String,
    @SerialName("sample_text") val sampleText: String = "",
    val voice: VoiceProfile = VoiceProfile(),
)

/** Una línea de diálogo detectada por el OCR, en orden de lectura. Editable antes de generar. */
@Serializable
data class Dialogue(
    val id: String,
    val text: String,
    val speaker: String? = null,
)

@Serializable
data class ScriptResponse(
    val status: String = "processing", // processing | awaiting_review | failed
    val characters: List<Character> = emptyList(),
    val dialogues: List<Dialogue> = emptyList(),
    val error: String? = null,
)

@Serializable
data class StartRequest(
    val language: String = "es",
    @SerialName("animation_level") val animationLevel: String = "basic", // basic | premium
    val voices: Map<String, VoiceProfile>,
)

object Phase {
    const val UPLOADING = "uploading"
    const val ANALYZING = "analyzing"
    const val REVIEW = "awaiting_review"
    const val RENDERING = "rendering"
    const val COMPLETED = "completed"
    const val FAILED = "failed"
}

@Serializable
data class ProgressEvent(
    val stage: String = "queued",
    val phase: String = Phase.UPLOADING,
    val progress: Int = 0,
    val eta: Int? = null,
    val status: String = "running", // running | completed | failed
    @SerialName("preview_url") val previewUrl: String? = null,
    val error: String? = null,
) {
    val isTerminal get() = status == "completed" || status == "failed"
}

@Serializable
data class ResultResponse(val url: String)
