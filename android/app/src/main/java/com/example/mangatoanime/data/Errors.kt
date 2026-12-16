package com.example.mangatoanime.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import retrofit2.HttpException
import java.io.IOException

/** Mensaje legible a partir de un error de red o de la API (campo "detail" de FastAPI). */
fun Throwable.userMessage(): String = when (this) {
    is IOException -> "Sin conexión. Comprueba tu red."
    is HttpException -> {
        val body = runCatching { response()?.errorBody()?.string() }.getOrNull()
        val detail = body?.let { runCatching { Json.parseToJsonElement(it).jsonObject["detail"] }.getOrNull() }
        when (detail) {
            is JsonPrimitive -> detail.content
            is JsonArray -> (detail.firstOrNull() as? JsonObject)?.get("msg")?.jsonPrimitive?.content ?: "Datos no válidos"
            else -> "Error del servidor (${code()})"
        }
    }
    else -> message ?: "Error inesperado"
}
