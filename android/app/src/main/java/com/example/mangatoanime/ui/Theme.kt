package com.example.mangatoanime.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val AnimePink = Color(0xFFFF4D8D)

private val Scheme = darkColorScheme(
    primary = AnimePink,
    onPrimary = Color.White,
    primaryContainer = Color(0xFF5C1A33),
    onPrimaryContainer = Color(0xFFFFD9E3),
    secondary = Color(0xFF8AB4FF),
    background = Color(0xFF121016),
    surface = Color(0xFF121016),
    surfaceContainer = Color(0xFF1C1921),
    surfaceContainerHigh = Color(0xFF26222C),
)

@Composable
fun AppTheme(content: @Composable () -> Unit) = MaterialTheme(colorScheme = Scheme, content = content)
