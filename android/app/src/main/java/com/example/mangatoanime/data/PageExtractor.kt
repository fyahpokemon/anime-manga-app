package com.example.mangatoanime.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.util.zip.ZipInputStream
import javax.inject.Inject

/** Convierte PDF / CBZ / imágenes sueltas en una lista ordenada de JPG listos para subir. */
class PageExtractor @Inject constructor(@ApplicationContext private val ctx: Context) {

    suspend fun extract(uris: List<Uri>, outDir: File): List<File> = withContext(Dispatchers.IO) {
        val dir = outDir.apply { mkdirs() }
        val result = mutableListOf<File>()
        var counter = 0
        fun next(ext: String) = File(dir, "%05d.%s".format(counter++, ext))

        for (uri in uris) {
            val name = displayName(uri).lowercase()
            val mime = ctx.contentResolver.getType(uri).orEmpty()
            when {
                mime == "application/pdf" || name.endsWith(".pdf") -> renderPdf(uri, ::next, result)
                name.endsWith(".cbz") || name.endsWith(".zip") || mime.contains("zip") -> readCbz(uri, ::next, result)
                else -> ctx.contentResolver.openInputStream(uri)?.use { input ->
                    val f = next(if (name.endsWith(".png")) "png" else "jpg")
                    f.outputStream().use { input.copyTo(it) }; result += f
                }
            }
        }
        result
    }

    private fun renderPdf(uri: Uri, next: (String) -> File, out: MutableList<File>) {
        val pfd: ParcelFileDescriptor = ctx.contentResolver.openFileDescriptor(uri, "r") ?: return
        PdfRenderer(pfd).use { renderer ->
            for (i in 0 until renderer.pageCount) {
                renderer.openPage(i).use { page ->
                    val scale = (1600f / page.width).coerceAtMost(2f)
                    val bmp = Bitmap.createBitmap((page.width * scale).toInt(), (page.height * scale).toInt(), Bitmap.Config.ARGB_8888)
                    bmp.eraseColor(Color.WHITE)
                    page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    val f = next("jpg")
                    f.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 90, it) }
                    bmp.recycle(); out += f
                }
            }
        }
    }

    private fun readCbz(uri: Uri, next: (String) -> File, out: MutableList<File>) {
        val entries = mutableListOf<Pair<String, File>>()
        val tmp = File(ctx.cacheDir, "cbz_${System.nanoTime()}").apply { mkdirs() }
        ctx.contentResolver.openInputStream(uri)?.use { raw ->
            ZipInputStream(raw.buffered()).use { zip ->
                var e = zip.nextEntry
                var i = 0
                while (e != null) {
                    val n = e.name.lowercase()
                    // Ignora los "resource forks" que macOS mete en los zip (__MACOSX/._001.jpg):
                    // no son imágenes y antes rompían el análisis de esa página.
                    val junk = n.startsWith("__macosx/") || n.substringAfterLast('/').startsWith("._")
                    if (!e.isDirectory && !junk && IMAGE_EXT.any { n.endsWith(it) }) {
                        val f = File(tmp, "${i++}.tmp")
                        f.outputStream().use { zip.copyTo(it) }
                        entries += e.name to f
                    }
                    e = zip.nextEntry
                }
            }
        }
        entries.sortedWith { a, b -> natural(a.first, b.first) }.forEach { (n, tmpFile) ->
            val ext = n.substringAfterLast('.').lowercase().let { if (it == "jpeg") "jpg" else it }
            val dest = next(ext)
            tmpFile.copyTo(dest, overwrite = true); out += dest
        }
        tmp.deleteRecursively()
    }

    /** Título legible para la biblioteca: nombre del primer archivo sin extensión. */
    fun titleFor(uris: List<Uri>): String {
        val base = uris.firstOrNull()?.let { displayName(it).substringBeforeLast('.') }.orEmpty().ifBlank { "Capítulo" }
        return if (uris.size > 1) "$base (+${uris.size - 1})" else base
    }

    /** Miniatura pequeña de la primera página, en almacenamiento persistente. */
    fun saveThumbnail(page: File, dest: File): File? = runCatching {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(page.path, bounds)
        var sample = 1
        while (bounds.outWidth / (sample * 2) >= 240) sample *= 2
        val bmp = BitmapFactory.decodeFile(page.path, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: return null
        dest.parentFile?.mkdirs()
        dest.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 80, it) }
        bmp.recycle()
        dest
    }.getOrNull()

    private fun displayName(uri: Uri): String =
        ctx.contentResolver.query(uri, null, null, null, null)?.use { c ->
            val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (c.moveToFirst() && idx >= 0) c.getString(idx) else null
        } ?: uri.lastPathSegment.orEmpty()

    private fun natural(a: String, b: String): Int {
        val ra = Regex("\\d+|\\D+").findAll(a).map { it.value }.toList()
        val rb = Regex("\\d+|\\D+").findAll(b).map { it.value }.toList()
        for (i in 0 until minOf(ra.size, rb.size)) {
            val x = ra[i]; val y = rb[i]
            val c = if (x[0].isDigit() && y[0].isDigit()) x.toLong().compareTo(y.toLong()) else x.compareTo(y)
            if (c != 0) return c
        }
        return ra.size - rb.size
    }

    companion object { private val IMAGE_EXT = listOf(".jpg", ".jpeg", ".png", ".webp") }
}
